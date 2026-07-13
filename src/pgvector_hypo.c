#include "postgres.h"

#include <math.h>

#include "access/itup.h"
#include "access/table.h"
#include "access/transam.h"
#include "catalog/namespace.h"
#include "catalog/partition.h"
#include "catalog/pg_opclass.h"
#include "catalog/pg_statistic.h"
#include "catalog/pg_type.h"
#include "catalog/pg_type_d.h"
#include "commands/defrem.h"
#include "commands/explain.h"
#include "commands/extension.h"
#include "fmgr.h"
#include "funcapi.h"
#include "miscadmin.h"
#include "nodes/makefuncs.h"
#include "nodes/pathnodes.h"
#include "optimizer/optimizer.h"
#include "optimizer/plancat.h"
#include "optimizer/planner.h"
#include "parser/parser.h"
#include "parser/parse_utilcmd.h"
#include "storage/bufpage.h"
#include "tcop/utility.h"
#include "utils/builtins.h"
#include "utils/float.h"
#include "utils/guc.h"
#include "utils/lsyscache.h"
#include "utils/memutils.h"
#include "utils/rel.h"
#include "utils/regproc.h"
#include "utils/selfuncs.h"
#include "utils/spccache.h"
#include "utils/syscache.h"

PG_MODULE_MAGIC;

#if PG_VERSION_NUM < 160000 || PG_VERSION_NUM >= 170000
#error "pgvector_hypo currently targets PostgreSQL 16 only"
#endif

#define PGVECTOR_HYPO_MAX_LISTS 32768
#define PGVECTOR_HYPO_MAX_DIMENSIONS 2000

#define PGVECTOR_HYPO_VECTOR_SIZE(_dim) \
	MAXALIGN(sizeof(int32) + sizeof(int16) + sizeof(int16) + sizeof(float) * (_dim))
#define PGVECTOR_HYPO_IVFFLAT_LIST_SIZE(_dim) \
	MAXALIGN(sizeof(BlockNumber) + sizeof(BlockNumber) + PGVECTOR_HYPO_VECTOR_SIZE(_dim))
#define PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE \
	MAXALIGN(sizeof(uint32) + sizeof(BlockNumber) + sizeof(uint16) + sizeof(uint16))

typedef struct HypoIvfflatIndex
{
	Oid			indexoid;
	Oid			relid;
	AttrNumber	attnum;
	Oid			relam;
	Oid			opclass;
	Oid			opfamily;
	Oid			opcintype;
	int			lists;
	int			dimensions;
	BlockNumber pages;
	bool		excludes_zero_vectors;
	char	   *column_name;
	char	   *name;
} HypoIvfflatIndex;

typedef struct PgvectorHypoVector
{
	int32		vl_len_;
	int16		dim;
	int16		unused;
	float		x[FLEXIBLE_ARRAY_MEMBER];
} PgvectorHypoVector;

typedef struct HypoIndexRegistry
{
	List	   *indexes;
	Oid			next_fake_oid;
} HypoIndexRegistry;

typedef struct PlannerSafetyState
{
	bool		is_simple_explain;
	int			planner_depth;
} PlannerSafetyState;

typedef struct IvfflatCostAdapter
{
	double		sequential_ratio;
} IvfflatCostAdapter;

static MemoryContext pgvector_hypo_context = NULL;
static HypoIndexRegistry hypo_registry = {NIL, FirstNormalObjectId - 1};
static PlannerSafetyState planner_safety = {false, 0};
static const IvfflatCostAdapter ivfflat_cost_adapter = {0.5};
static bool pgvector_hypo_enabled = true;

static ProcessUtility_hook_type prev_ProcessUtility_hook = NULL;
static planner_hook_type prev_planner_hook = NULL;
static get_relation_info_hook_type prev_get_relation_info_hook = NULL;
static explain_get_index_name_hook_type prev_explain_get_index_name_hook = NULL;

void		_PG_init(void);
void		_PG_fini(void);

PG_FUNCTION_INFO_V1(pgvector_hypo_add_ivfflat);
PG_FUNCTION_INFO_V1(pgvector_hypo_create_index);
PG_FUNCTION_INFO_V1(pgvector_hypo_drop_index);
PG_FUNCTION_INFO_V1(pgvector_hypo_reset);
PG_FUNCTION_INFO_V1(pgvector_hypo_list);

static BlockNumber estimate_ivfflat_pages(double indexed_tuples, int dimensions,
										  int lists);
static double estimate_indexed_tuples(Relation relation, AttrNumber attnum,
									  double reltuples,
									  bool excludes_zero_vectors);
static bool ivfflat_excludes_zero_vectors(Oid opclass);
static Oid registry_allocate_oid(void);
static Oid get_vector_type_oid(void);
static List *build_hypo_index_tlist(Relation relation, RelOptInfo *rel,
									AttrNumber attnum);
static IndexOptInfo *make_hypo_index_info(Relation relation, RelOptInfo *rel,
										  HypoIvfflatIndex *entry,
										  AttrNumber attnum, int dimensions);
static PlannedStmt *pgvector_hypo_planner(Query *parse,
										 const char *query_string,
										 int cursor_options,
										 ParamListInfo bound_params);

static void
ensure_memory_context(void)
{
	if (pgvector_hypo_context == NULL)
		pgvector_hypo_context = AllocSetContextCreate(TopMemoryContext,
													  "pgvector_hypo context",
													  ALLOCSET_DEFAULT_SIZES);
}

static void
registry_reset(void)
{
	if (pgvector_hypo_context != NULL)
		MemoryContextReset(pgvector_hypo_context);

	hypo_registry.indexes = NIL;
	hypo_registry.next_fake_oid = FirstNormalObjectId - 1;
}

static HypoIvfflatIndex *
registry_find(Oid indexoid)
{
	ListCell   *lc;

	foreach(lc, hypo_registry.indexes)
	{
		HypoIvfflatIndex *entry = lfirst(lc);

		if (entry->indexoid == indexoid)
			return entry;
	}

	return NULL;
}

static Oid
registry_allocate_oid(void)
{
	Oid			candidate;
	uint32		attempt;

	/*
	 * PostgreSQL reserves this low range for generated catalog objects; normal
	 * relation OIDs start at FirstNormalObjectId.  Scan downward for stable
	 * names, checking pg_class and the session registry before every use.
	 */
	for (attempt = 0;
		 attempt < FirstNormalObjectId - FirstGenbkiObjectId;
		 attempt++)
	{
		CHECK_FOR_INTERRUPTS();

		candidate = hypo_registry.next_fake_oid--;
		if (hypo_registry.next_fake_oid < FirstGenbkiObjectId)
			hypo_registry.next_fake_oid = FirstNormalObjectId - 1;

		if (!SearchSysCacheExists1(RELOID, ObjectIdGetDatum(candidate)) &&
			registry_find(candidate) == NULL)
			return candidate;
	}

	ereport(ERROR,
			(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
			 errmsg("no fake OIDs are available for hypothetical indexes"),
			 errhint("Drop hypothetical indexes or reset the session registry.")));

	pg_unreachable();
}

static bool
registry_index_matches_relation(HypoIvfflatIndex *entry, Oid relid)
{
	List	   *ancestors;
	bool		matches;

	if (entry->relid == relid)
		return true;
	if (!get_rel_relispartition(relid))
		return false;

	ancestors = get_partition_ancestors(relid);
	matches = list_member_oid(ancestors, entry->relid);
	list_free(ancestors);

	return matches;
}

static bool
registry_add_relation_indexes(Relation relation, RelOptInfo *rel, Oid relid)
{
	ListCell   *lc;
	bool		added = false;

	foreach(lc, hypo_registry.indexes)
	{
		HypoIvfflatIndex *entry = lfirst(lc);

		if (registry_index_matches_relation(entry, relid))
		{
			const FormData_pg_attribute *attribute;
			AttrNumber	relation_attnum;

			if (entry->relid == relid)
				relation_attnum = entry->attnum;
			else
				relation_attnum = get_attnum(relid, entry->column_name);

			if (relation_attnum < 1 ||
				relation_attnum > RelationGetNumberOfAttributes(relation))
				continue;

			attribute = TupleDescAttr(RelationGetDescr(relation),
									  relation_attnum - 1);
			if (attribute->attisdropped ||
				attribute->atttypid != entry->opcintype ||
				attribute->atttypmod < 1 ||
				attribute->atttypmod > PGVECTOR_HYPO_MAX_DIMENSIONS)
				continue;

			rel->indexlist = lappend(rel->indexlist,
									 make_hypo_index_info(relation, rel, entry,
														  relation_attnum,
														  attribute->atttypmod));
			added = true;
		}
	}

	return added;
}

static bool
registry_drop(Oid indexoid)
{
	ListCell   *lc;

	foreach(lc, hypo_registry.indexes)
	{
		HypoIvfflatIndex *entry = lfirst(lc);

		if (entry->indexoid == indexoid)
		{
			hypo_registry.indexes =
				list_delete_ptr(hypo_registry.indexes, entry);
			pfree(entry->column_name);
			pfree(entry->name);
			pfree(entry);
			return true;
		}
	}

	return false;
}

static HypoIvfflatIndex *
registry_add_ivfflat(Oid relid, AttrNumber attnum, Oid relam, Oid opclass,
					 Oid opfamily, Oid opcintype, int32 lists,
					 int dimensions, double indexed_tuples,
					 bool excludes_zero_vectors, const char *relname,
					 const char *column_name)
{
	HypoIvfflatIndex *entry;

	ensure_memory_context();

	entry = palloc0(sizeof(HypoIvfflatIndex));
	entry->indexoid = registry_allocate_oid();
	entry->relid = relid;
	entry->attnum = attnum;
	entry->relam = relam;
	entry->opclass = opclass;
	entry->opfamily = opfamily;
	entry->opcintype = opcintype;
	entry->lists = lists;
	entry->dimensions = dimensions;
	entry->pages = estimate_ivfflat_pages(indexed_tuples, dimensions, lists);
	entry->excludes_zero_vectors = excludes_zero_vectors;
	entry->column_name = pstrdup(column_name);
	entry->name = psprintf("<%u>pgvector_hypo_%s_%s_ivfflat",
						   entry->indexoid, relname, column_name);

	hypo_registry.indexes = lcons(entry, hypo_registry.indexes);

	return entry;
}

static bool
is_simple_explain(Node *node)
{
	Node	   *query;
	ListCell   *lc;

	if (node == NULL)
		return false;

	node = (Node *) ((PlannedStmt *) node)->utilityStmt;
	if (node == NULL || !IsA(node, ExplainStmt))
		return false;

	foreach(lc, ((ExplainStmt *) node)->options)
	{
		DefElem    *opt = (DefElem *) lfirst(lc);

		if (strcmp(opt->defname, "analyze") == 0 && defGetBoolean(opt))
			return false;
	}

	query = ((ExplainStmt *) node)->query;
	if (IsA(query, ExecuteStmt) ||
		(IsA(query, Query) &&
		 ((Query *) query)->utilityStmt != NULL &&
		 IsA(((Query *) query)->utilityStmt, ExecuteStmt)))
		return false;

	return true;
}

static void
pgvector_hypo_ProcessUtility(PlannedStmt *pstmt, const char *queryString,
							 bool readOnlyTree,
							 ProcessUtilityContext context,
							 ParamListInfo params,
							 QueryEnvironment *queryEnv,
							 DestReceiver *dest,
							 QueryCompletion *qc)
{
	PlannerSafetyState save_planner_safety = planner_safety;

	planner_safety.is_simple_explain = is_simple_explain((Node *) pstmt);

	PG_TRY();
	{
		if (prev_ProcessUtility_hook != NULL)
			prev_ProcessUtility_hook(pstmt, queryString, readOnlyTree, context,
									 params, queryEnv, dest, qc);
		else
			standard_ProcessUtility(pstmt, queryString, readOnlyTree, context,
									params, queryEnv, dest, qc);
	}
	PG_FINALLY();
	{
		planner_safety = save_planner_safety;
	}
	PG_END_TRY();
}

static PlannedStmt *
pgvector_hypo_planner(Query *parse, const char *query_string,
					  int cursor_options, ParamListInfo bound_params)
{
	PlannedStmt *result;

	planner_safety.planner_depth++;

	PG_TRY();
	{
		if (prev_planner_hook != NULL)
			result = prev_planner_hook(parse, query_string, cursor_options,
									   bound_params);
		else
			result = standard_planner(parse, query_string, cursor_options,
									  bound_params);
	}
	PG_FINALLY();
	{
		planner_safety.planner_depth--;
	}
	PG_END_TRY();

	return result;
}

static double
ceil_div_double(double numerator, double denominator)
{
	if (numerator <= 0)
		return 0;

	return ceil(numerator / denominator);
}

static Oid
get_vector_type_oid(void)
{
	Oid			extension_oid;
	Oid			namespace_oid;

	extension_oid = get_extension_oid("vector", false);
	namespace_oid = get_extension_schema(extension_oid);

	return GetSysCacheOid2(TYPENAMENSP, Anum_pg_type_oid,
						   CStringGetDatum("vector"),
						   ObjectIdGetDatum(namespace_oid));
}

static double
estimate_mcv_zero_fraction(HeapTuple stats_tuple)
{
	AttStatsSlot mcv_slot;
	double		zero_fraction = 0.0;
	int			i;

	if (!get_attstatsslot(&mcv_slot, stats_tuple, STATISTIC_KIND_MCV,
						InvalidOid,
						ATTSTATSSLOT_VALUES | ATTSTATSSLOT_NUMBERS))
		return 0.0;

	for (i = 0; i < Min(mcv_slot.nvalues, mcv_slot.nnumbers); i++)
	{
		Pointer		original = DatumGetPointer(mcv_slot.values[i]);
		PgvectorHypoVector *vector = (PgvectorHypoVector *)
			PG_DETOAST_DATUM(mcv_slot.values[i]);
		Size		minimum_size;
		bool		is_zero = true;
		int			dimension;

		dimension = vector->dim;
		minimum_size = offsetof(PgvectorHypoVector, x) +
			sizeof(float) * Max(dimension, 0);
		if (dimension < 1 || VARSIZE_ANY(vector) < minimum_size)
			is_zero = false;
		else
		{
			int			j;

			for (j = 0; j < dimension; j++)
			{
				if (vector->x[j] != 0.0)
				{
					is_zero = false;
					break;
				}
			}
		}

		if (is_zero)
			zero_fraction += mcv_slot.numbers[i];
		if ((Pointer) vector != original)
			pfree(vector);
	}

	free_attstatsslot(&mcv_slot);
	return Min(Max(zero_fraction, 0.0), 1.0);
}

static double
estimate_indexed_tuples(Relation relation, AttrNumber attnum, double reltuples,
						bool excludes_zero_vectors)
{
	HeapTuple	stats_tuple;
	double		indexed_tuples = Max(reltuples, 0.0);
	bool		inherited;

	inherited = relation->rd_rel->relkind == RELKIND_PARTITIONED_TABLE;
	stats_tuple = SearchSysCache3(STATRELATTINH,
								  ObjectIdGetDatum(RelationGetRelid(relation)),
								  Int16GetDatum(attnum),
								  BoolGetDatum(inherited));
	if (HeapTupleIsValid(stats_tuple))
	{
		Form_pg_statistic stats = (Form_pg_statistic) GETSTRUCT(stats_tuple);
		double		null_fraction = Min(Max((double) stats->stanullfrac, 0.0),
										1.0);
		double		excluded_fraction = null_fraction;

		/* pgvector does not store NULL vectors in IVFFlat indexes. */
		if (excludes_zero_vectors)
			excluded_fraction += estimate_mcv_zero_fraction(stats_tuple);
		indexed_tuples *= 1.0 - Min(excluded_fraction, 1.0);
		ReleaseSysCache(stats_tuple);
	}

	return indexed_tuples;
}

static bool
ivfflat_excludes_zero_vectors(Oid opclass)
{
	HeapTuple	opclass_tuple;
	bool		excludes_zero_vectors;

	opclass_tuple = SearchSysCache1(CLAOID, ObjectIdGetDatum(opclass));
	if (!HeapTupleIsValid(opclass_tuple))
		elog(ERROR, "cache lookup failed for operator class %u", opclass);

	excludes_zero_vectors = strcmp(NameStr(((Form_pg_opclass)
										 GETSTRUCT(opclass_tuple))->opcname),
								   "vector_cosine_ops") == 0;
	ReleaseSysCache(opclass_tuple);

	return excludes_zero_vectors;
}

static BlockNumber
estimate_ivfflat_pages(double indexed_tuples, int dimensions, int lists)
{
	Size		page_usable;
	Size		list_item_size;
	Size		tuple_item_size;
	double		list_pages;
	double		tuple_pages;
	double		tuples_per_list;
	double		pages;

	page_usable = BLCKSZ - SizeOfPageHeaderData - PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE;
	list_item_size = PGVECTOR_HYPO_IVFFLAT_LIST_SIZE(dimensions) + sizeof(ItemIdData);
	tuple_item_size = MAXALIGN(IndexInfoFindDataOffset(0) +
							   PGVECTOR_HYPO_VECTOR_SIZE(dimensions)) +
		sizeof(ItemIdData);

	list_pages = ceil_div_double((double) lists * list_item_size, page_usable);
	tuples_per_list = Max(indexed_tuples, 0.0) / lists;
	tuple_pages = lists *
		Max(ceil_div_double(tuples_per_list * tuple_item_size, page_usable), 1.0);
	pages = 1 + list_pages + tuple_pages;

	if (pages < 1)
		pages = 1;
	if (pages > MaxBlockNumber)
		pages = MaxBlockNumber;

	return (BlockNumber) pages;
}

static void
hypo_ivfflat_costestimate(PlannerInfo *root, IndexPath *path, double loop_count,
						  Cost *indexStartupCost, Cost *indexTotalCost,
						  Selectivity *indexSelectivity,
						  double *indexCorrelation, double *indexPages)
{
	HypoIvfflatIndex *entry = registry_find(path->indexinfo->indexoid);
	GenericCosts costs;
	double		ratio;
	double		startupPages;
	double		spc_seq_page_cost;
	int			ivfflat_probes;

	if (entry == NULL || path->indexorderbys == NIL)
	{
		*indexStartupCost = get_float8_infinity();
		*indexTotalCost = get_float8_infinity();
		*indexSelectivity = 0;
		*indexCorrelation = 0;
		*indexPages = 0;
		return;
	}

	MemSet(&costs, 0, sizeof(costs));
	genericcostestimate(root, path, loop_count, &costs);

	ivfflat_probes = pg_strtoint32(GetConfigOption("ivfflat.probes", false,
												 false));
	ratio = ((double) Max(ivfflat_probes, 1)) / Max(entry->lists, 1);
	if (ratio > 1.0)
		ratio = 1.0;

	get_tablespace_page_costs(path->indexinfo->reltablespace, NULL,
							  &spc_seq_page_cost);

	costs.indexTotalCost -= ivfflat_cost_adapter.sequential_ratio *
		costs.numIndexPages *
		(costs.spc_random_page_cost - spc_seq_page_cost);

	costs.indexStartupCost = costs.indexTotalCost * ratio;

	startupPages = costs.numIndexPages * ratio;
	if (startupPages > path->indexinfo->rel->pages && ratio < 0.5)
	{
		costs.indexStartupCost -=
			(1 - ivfflat_cost_adapter.sequential_ratio) *
			startupPages * (costs.spc_random_page_cost - spc_seq_page_cost);
		costs.indexStartupCost -= (startupPages - path->indexinfo->rel->pages) *
			spc_seq_page_cost;
	}

	*indexStartupCost = costs.indexStartupCost;
	*indexTotalCost = costs.indexTotalCost;
	*indexSelectivity = costs.indexSelectivity;
	*indexCorrelation = costs.indexCorrelation;
	*indexPages = costs.numIndexPages;
}

static List *
build_hypo_index_tlist(Relation relation, RelOptInfo *rel, AttrNumber attnum)
{
	const FormData_pg_attribute *attribute;
	Expr	   *indexvar;

	attribute = TupleDescAttr(RelationGetDescr(relation), attnum - 1);
	indexvar = (Expr *) makeVar(rel->relid,
							   attnum,
							   attribute->atttypid,
							   attribute->atttypmod,
							   attribute->attcollation,
							   0);

	return list_make1(makeTargetEntry(indexvar, 1, NULL, false));
}

static IndexOptInfo *
make_hypo_index_info(Relation relation, RelOptInfo *rel,
					 HypoIvfflatIndex *entry, AttrNumber attnum, int dimensions)
{
	IndexOptInfo *index = makeNode(IndexOptInfo);
	double		indexed_tuples = estimate_indexed_tuples(relation, attnum,
												  rel->tuples,
												  entry->excludes_zero_vectors);
	BlockNumber pages = estimate_ivfflat_pages(indexed_tuples, dimensions,
											   entry->lists);

	index->indexoid = entry->indexoid;
	index->reltablespace = rel->reltablespace;
	index->rel = rel;
	index->pages = pages;
	index->tuples = rel->tuples;
	index->tree_height = -1;
	index->ncolumns = 1;
	index->nkeycolumns = 1;

	index->indexkeys = (int *) palloc(sizeof(int));
	index->indexkeys[0] = attnum;

	index->indexcollations = (Oid *) palloc(sizeof(Oid));
	index->indexcollations[0] = InvalidOid;

	index->opfamily = (Oid *) palloc(sizeof(Oid));
	index->opfamily[0] = entry->opfamily;

	index->opcintype = (Oid *) palloc(sizeof(Oid));
	index->opcintype[0] = entry->opcintype;

	index->sortopfamily = NULL;
	index->reverse_sort = NULL;
	index->nulls_first = NULL;

	index->opclassoptions = (bytea **) palloc0(sizeof(bytea *));

	index->canreturn = (bool *) palloc(sizeof(bool));
	index->canreturn[0] = false;

	index->relam = entry->relam;
	index->indexprs = NIL;
	index->indpred = NIL;
	index->indextlist = build_hypo_index_tlist(relation, rel, attnum);
	index->indrestrictinfo = rel->baserestrictinfo;
	index->predOK = false;
	index->unique = false;
	index->immediate = false;
	index->hypothetical = true;

	index->amcanorderbyop = true;
	index->amoptionalkey = true;
	index->amsearcharray = false;
	index->amsearchnulls = false;
	index->amhasgettuple = true;
	index->amhasgetbitmap = false;
	index->amcanparallel = false;
	index->amcanmarkpos = false;
	index->amcostestimate = hypo_ivfflat_costestimate;

	return index;
}

static void
pgvector_hypo_get_relation_info(PlannerInfo *root, Oid relationObjectId,
								bool inhparent, RelOptInfo *rel)
{
	if (planner_safety.is_simple_explain && planner_safety.planner_depth == 1 &&
		pgvector_hypo_enabled)
	{
		Relation	relation;

		relation = table_open(relationObjectId, AccessShareLock);

		if (relation->rd_rel->relkind == RELKIND_RELATION ||
			relation->rd_rel->relkind == RELKIND_MATVIEW)
			(void) registry_add_relation_indexes(relation, rel,
												relationObjectId);

		table_close(relation, AccessShareLock);
	}

	if (prev_get_relation_info_hook != NULL)
		prev_get_relation_info_hook(root, relationObjectId, inhparent, rel);
}

static const char *
pgvector_hypo_explain_get_index_name(Oid indexId)
{
	HypoIvfflatIndex *entry = registry_find(indexId);

	if (planner_safety.is_simple_explain && pgvector_hypo_enabled && entry != NULL)
		return entry->name;

	if (prev_explain_get_index_name_hook != NULL)
		return prev_explain_get_index_name_hook(indexId);

	return NULL;
}

static Oid
add_hypo_ivfflat(Oid relid, char *column_name, int32 lists, char *opclass_name)
{
	AttrNumber	attnum;
	Oid			relam;
	Oid			opclass;
	Oid			opcintype;
	Oid			atttype;
	Relation	relation;
	TupleDesc	tupdesc;
	int			dimensions;
	double		indexed_tuples;
	bool		excludes_zero_vectors;
	char	   *relname;
	MemoryContext oldcontext;
	HypoIvfflatIndex *entry;

	if (lists < 1 || lists > PGVECTOR_HYPO_MAX_LISTS)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("lists must be between 1 and %d", PGVECTOR_HYPO_MAX_LISTS)));

	relation = table_open(relid, AccessShareLock);
	if (relation->rd_rel->relkind != RELKIND_RELATION &&
		relation->rd_rel->relkind != RELKIND_MATVIEW &&
		relation->rd_rel->relkind != RELKIND_PARTITIONED_TABLE)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_WRONG_OBJECT_TYPE),
				 errmsg("hypothetical IVFFlat indexes require a table, partitioned table, or materialized view")));
	}

	attnum = get_attnum(relid, column_name);
	if (attnum == InvalidAttrNumber)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_UNDEFINED_COLUMN),
				 errmsg("column \"%s\" does not exist", column_name)));
	}

	relam = get_am_oid("ivfflat", false);
	opclass = get_opclass_oid(relam,
							 stringToQualifiedNameList(opclass_name, NULL),
							 false);
	opcintype = get_opclass_input_type(opclass);
	atttype = get_atttype(relid, attnum);

	if (atttype != opcintype || atttype != get_vector_type_oid())
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_DATATYPE_MISMATCH),
				 errmsg("only fixed-dimension vector columns are supported")));
	}

	tupdesc = RelationGetDescr(relation);
	dimensions = TupleDescAttr(tupdesc, attnum - 1)->atttypmod;
	if (dimensions < 1)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("column \"%s\" must have vector dimensions", column_name)));
	}
	if (dimensions > PGVECTOR_HYPO_MAX_DIMENSIONS)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
				 errmsg("column cannot have more than %d dimensions for ivfflat index",
						PGVECTOR_HYPO_MAX_DIMENSIONS)));
	}

	excludes_zero_vectors = ivfflat_excludes_zero_vectors(opclass);
	indexed_tuples = estimate_indexed_tuples(relation, attnum,
											 relation->rd_rel->reltuples,
											 excludes_zero_vectors);
	relname = get_rel_name(relid);
	ensure_memory_context();
	oldcontext = MemoryContextSwitchTo(pgvector_hypo_context);

	entry = registry_add_ivfflat(relid, attnum, relam, opclass,
									 get_opclass_family(opclass), opcintype, lists,
									 dimensions, indexed_tuples,
									 excludes_zero_vectors,
									 relname, column_name);

	MemoryContextSwitchTo(oldcontext);
	pfree(relname);
	table_close(relation, AccessShareLock);

	return entry->indexoid;
}

static int32
get_ivfflat_lists(List *options)
{
	ListCell   *lc;
	int32		lists = 100;
	bool		found = false;

	foreach(lc, options)
	{
		DefElem    *def = (DefElem *) lfirst(lc);

		if (strcmp(def->defname, "lists") != 0)
			ereport(ERROR,
					(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
					 errmsg("unsupported ivfflat option \"%s\"", def->defname)));

		if (found)
			ereport(ERROR,
					(errcode(ERRCODE_SYNTAX_ERROR),
					 errmsg("option \"lists\" specified more than once")));

		lists = defGetInt32(def);
		found = true;
	}

	return lists;
}

void
_PG_init(void)
{
	DefineCustomBoolVariable("pgvector_hypo.enabled",
						 "Enables hypothetical pgvector indexes.",
						 NULL,
						 &pgvector_hypo_enabled,
						 true,
						 PGC_USERSET,
						 0,
						 NULL,
						 NULL,
						 NULL);

	prev_ProcessUtility_hook = ProcessUtility_hook;
	ProcessUtility_hook = pgvector_hypo_ProcessUtility;
	prev_planner_hook = planner_hook;
	planner_hook = pgvector_hypo_planner;
	prev_get_relation_info_hook = get_relation_info_hook;
	get_relation_info_hook = pgvector_hypo_get_relation_info;
	prev_explain_get_index_name_hook = explain_get_index_name_hook;
	explain_get_index_name_hook = pgvector_hypo_explain_get_index_name;

	ensure_memory_context();
}

void
_PG_fini(void)
{
	ProcessUtility_hook = prev_ProcessUtility_hook;
	planner_hook = prev_planner_hook;
	get_relation_info_hook = prev_get_relation_info_hook;
	explain_get_index_name_hook = prev_explain_get_index_name_hook;
}

Datum
pgvector_hypo_add_ivfflat(PG_FUNCTION_ARGS)
{
	Oid			relid = PG_GETARG_OID(0);
	char	   *column_name = text_to_cstring(PG_GETARG_TEXT_PP(1));
	int32		lists = PG_GETARG_INT32(2);
	char	   *opclass_name = text_to_cstring(PG_GETARG_TEXT_PP(3));

	PG_RETURN_OID(add_hypo_ivfflat(relid, column_name, lists, opclass_name));
}

Datum
pgvector_hypo_create_index(PG_FUNCTION_ARGS)
{
	char	   *sql = text_to_cstring(PG_GETARG_TEXT_PP(0));
	List	   *parsetree_list;
	RawStmt    *rawstmt;
	IndexStmt  *stmt;
	IndexElem  *elem;
	Oid			relid;
	int32		lists;
	char	   *opclass_name = "vector_l2_ops";
	ReturnSetInfo *rsinfo = (ReturnSetInfo *) fcinfo->resultinfo;
	Tuplestorestate *tupstore;
	TupleDesc	tupdesc;
	MemoryContext oldcontext;
	Oid			indexoid;
	HypoIvfflatIndex *entry;
	Datum		values[2];
	bool		nulls[2] = {false, false};

	if (rsinfo == NULL || !IsA(rsinfo, ReturnSetInfo))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("set-valued function called in context that cannot accept a set")));

	if (!(rsinfo->allowedModes & SFRM_Materialize))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("materialize mode required, but it is not allowed in this context")));

	parsetree_list = pg_parse_query(sql);
	if (list_length(parsetree_list) != 1)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only one CREATE INDEX statement is supported")));

	rawstmt = linitial_node(RawStmt, parsetree_list);
	if (!IsA(rawstmt->stmt, IndexStmt))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only CREATE INDEX statements are supported")));

	stmt = (IndexStmt *) rawstmt->stmt;

	relid = RangeVarGetRelid(stmt->relation, AccessShareLock, false);
	stmt = transformIndexStmt(relid, stmt, sql);

	if (stmt->unique || stmt->primary || stmt->isconstraint)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("unique and constraint indexes are not supported")));

	if (stmt->accessMethod == NULL || strcmp(stmt->accessMethod, "ivfflat") != 0)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only ivfflat indexes are supported")));

	if (list_length(stmt->indexParams) != 1 || stmt->indexIncludingParams != NIL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only single-column indexes are supported")));

	if (stmt->whereClause != NULL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("partial indexes are not supported")));

	elem = linitial_node(IndexElem, stmt->indexParams);
	if (elem->name == NULL || elem->expr != NULL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("expression indexes are not supported")));

	if (elem->collation != NIL ||
		elem->ordering != SORTBY_DEFAULT ||
		elem->nulls_ordering != SORTBY_NULLS_DEFAULT)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("collation and ordering options are not supported")));

	if (elem->opclass != NIL)
		opclass_name = NameListToString(elem->opclass);

	lists = get_ivfflat_lists(stmt->options);

	indexoid = add_hypo_ivfflat(relid, elem->name, lists, opclass_name);
	entry = registry_find(indexoid);

	oldcontext = MemoryContextSwitchTo(rsinfo->econtext->ecxt_per_query_memory);

	tupdesc = CreateTemplateTupleDesc(2);
	TupleDescInitEntry(tupdesc, (AttrNumber) 1, "indexrelid", OIDOID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 2, "indexname", TEXTOID, -1, 0);

	tupstore = tuplestore_begin_heap(true, false, work_mem);

	values[0] = ObjectIdGetDatum(entry->indexoid);
	values[1] = CStringGetTextDatum(entry->name);
	tuplestore_putvalues(tupstore, tupdesc, values, nulls);

	rsinfo->returnMode = SFRM_Materialize;
	rsinfo->setResult = tupstore;
	rsinfo->setDesc = tupdesc;

	MemoryContextSwitchTo(oldcontext);

	PG_RETURN_NULL();
}

Datum
pgvector_hypo_drop_index(PG_FUNCTION_ARGS)
{
	Oid			indexoid = PG_GETARG_OID(0);

	PG_RETURN_BOOL(registry_drop(indexoid));
}

Datum
pgvector_hypo_reset(PG_FUNCTION_ARGS)
{
	registry_reset();

	PG_RETURN_VOID();
}

Datum
pgvector_hypo_list(PG_FUNCTION_ARGS)
{
	ReturnSetInfo *rsinfo = (ReturnSetInfo *) fcinfo->resultinfo;
	Tuplestorestate *tupstore;
	TupleDesc	tupdesc;
	MemoryContext oldcontext;
	ListCell   *lc;

	if (rsinfo == NULL || !IsA(rsinfo, ReturnSetInfo))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("set-valued function called in context that cannot accept a set")));

	if (!(rsinfo->allowedModes & SFRM_Materialize))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("materialize mode required, but it is not allowed in this context")));

	oldcontext = MemoryContextSwitchTo(rsinfo->econtext->ecxt_per_query_memory);

	tupdesc = CreateTemplateTupleDesc(7);
	TupleDescInitEntry(tupdesc, (AttrNumber) 1, "indexoid", OIDOID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 2, "tableoid", OIDOID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 3, "attnum", INT2OID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 4, "lists", INT4OID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 5, "dimensions", INT4OID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 6, "pages", INT4OID, -1, 0);
	TupleDescInitEntry(tupdesc, (AttrNumber) 7, "name", TEXTOID, -1, 0);

	tupstore = tuplestore_begin_heap(true, false, work_mem);

	foreach(lc, hypo_registry.indexes)
	{
		HypoIvfflatIndex *entry = lfirst(lc);
		Datum		values[7];
		bool		nulls[7] = {false, false, false, false, false, false, false};

		values[0] = ObjectIdGetDatum(entry->indexoid);
		values[1] = ObjectIdGetDatum(entry->relid);
		values[2] = Int16GetDatum(entry->attnum);
		values[3] = Int32GetDatum(entry->lists);
		values[4] = Int32GetDatum(entry->dimensions);
		values[5] = Int32GetDatum((int32) entry->pages);
		values[6] = CStringGetTextDatum(entry->name);
		tuplestore_putvalues(tupstore, tupdesc, values, nulls);
	}

	rsinfo->returnMode = SFRM_Materialize;
	rsinfo->setResult = tupstore;
	rsinfo->setDesc = tupdesc;

	MemoryContextSwitchTo(oldcontext);

	PG_RETURN_NULL();
}
