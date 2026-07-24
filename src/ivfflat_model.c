#include "postgres.h"

#include <math.h>

#include "access/itup.h"
#include "access/table.h"
#include "catalog/namespace.h"
#include "catalog/partition.h"
#include "catalog/pg_class.h"
#include "catalog/pg_opclass.h"
#include "catalog/pg_statistic.h"
#include "catalog/pg_type.h"
#include "catalog/pg_type_d.h"
#include "commands/extension.h"
#include "commands/defrem.h"
#include "nodes/makefuncs.h"
#include "optimizer/optimizer.h"
#include "optimizer/plancat.h"
#include "storage/bufpage.h"
#include "utils/builtins.h"
#include "utils/float.h"
#include "utils/guc.h"
#include "utils/lsyscache.h"
#include "utils/rel.h"
#include "utils/regproc.h"
#include "utils/selfuncs.h"
#include "utils/spccache.h"
#include "utils/syscache.h"

#include "ivfflat_model.h"
#include "registration.h"

#define PGVECTOR_HYPO_VECTOR_SIZE(_dim) \
	MAXALIGN(sizeof(int32) + sizeof(int16) + sizeof(int16) + sizeof(float) * (_dim))
#define PGVECTOR_HYPO_IVFFLAT_LIST_SIZE(_dim) \
	MAXALIGN(sizeof(BlockNumber) + sizeof(BlockNumber) + PGVECTOR_HYPO_VECTOR_SIZE(_dim))
#define PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE \
	MAXALIGN(sizeof(uint32) + sizeof(BlockNumber) + sizeof(uint16) + sizeof(uint16))

typedef struct PgvectorHypoVector
{
	int32		vl_len_;
	int16		dim;
	int16		unused;
	float		x[FLEXIBLE_ARRAY_MEMBER];
} PgvectorHypoVector;

struct IvfflatModel
{
	Oid			indexoid;
	Oid			relid;
	AttrNumber	attnum;
	Oid			relam;
	Oid			opclass;
	Oid			opfamily;
	Oid			opcintype;
	int32		lists;
	int			dimensions;
	BlockNumber pages;
	bool		excludes_zero_vectors;
	char	   *relation_name;
	char	   *column_name;
	char	   *name;
};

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
	Oid			extension_oid = get_extension_oid("vector", false);
	Oid			namespace_oid = get_extension_schema(extension_oid);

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
		int			dimension = vector->dim;
		int			j;

		minimum_size = offsetof(PgvectorHypoVector, x) +
			sizeof(float) * Max(dimension, 0);
		if (dimension < 1 || VARSIZE_ANY(vector) < minimum_size)
			is_zero = false;
		else
		{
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
	bool		inherited =
		relation->rd_rel->relkind == RELKIND_PARTITIONED_TABLE;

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
	Size		page_usable =
		BLCKSZ - SizeOfPageHeaderData - PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE;
	Size		list_item_size =
		PGVECTOR_HYPO_IVFFLAT_LIST_SIZE(dimensions) + sizeof(ItemIdData);
	Size		tuple_item_size =
		MAXALIGN(IndexInfoFindDataOffset(0) +
				 PGVECTOR_HYPO_VECTOR_SIZE(dimensions)) + sizeof(ItemIdData);
	double		list_pages;
	double		tuple_pages;
	double		tuples_per_list;
	double		pages;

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

IvfflatModel *
ivfflat_model_create(Oid relid, const char *column_name, int32 lists,
					 const char *opclass_name)
{
	IvfflatModel *model;
	Relation	relation;
	TupleDesc	tupdesc;
	Oid			atttype;
	double		indexed_tuples;

	if (lists < 1 || lists > PGVECTOR_HYPO_MAX_LISTS)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("lists must be between 1 and %d",
						PGVECTOR_HYPO_MAX_LISTS)));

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

	model = palloc0(sizeof(IvfflatModel));
	model->relid = relid;
	model->attnum = get_attnum(relid, column_name);
	if (model->attnum == InvalidAttrNumber)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_UNDEFINED_COLUMN),
				 errmsg("column \"%s\" does not exist", column_name)));
	}

	model->relam = get_am_oid("ivfflat", false);
	model->opclass = get_opclass_oid(
		model->relam, stringToQualifiedNameList(opclass_name, NULL), false);
	model->opcintype = get_opclass_input_type(model->opclass);
	atttype = get_atttype(relid, model->attnum);
	if (atttype != model->opcintype || atttype != get_vector_type_oid())
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_DATATYPE_MISMATCH),
				 errmsg("only fixed-dimension vector columns are supported")));
	}

	tupdesc = RelationGetDescr(relation);
	model->dimensions = TupleDescAttr(tupdesc, model->attnum - 1)->atttypmod;
	if (model->dimensions < 1)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("column \"%s\" must have vector dimensions", column_name)));
	}
	if (model->dimensions > PGVECTOR_HYPO_MAX_DIMENSIONS)
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
				 errmsg("column cannot have more than %d dimensions for ivfflat index",
						PGVECTOR_HYPO_MAX_DIMENSIONS)));
	}

	model->opfamily = get_opclass_family(model->opclass);
	model->lists = lists;
	model->excludes_zero_vectors =
		ivfflat_excludes_zero_vectors(model->opclass);
	indexed_tuples = estimate_indexed_tuples(
		relation, model->attnum, relation->rd_rel->reltuples,
		model->excludes_zero_vectors);
	model->pages = estimate_ivfflat_pages(
		indexed_tuples, model->dimensions, model->lists);
	model->relation_name = get_rel_name(relid);
	model->column_name = pstrdup(column_name);

	table_close(relation, AccessShareLock);
	return model;
}

void
ivfflat_model_assign_identity(IvfflatModel *model, Oid indexoid)
{
	model->indexoid = indexoid;
	model->name = psprintf("<%u>pgvector_hypo_%s_%s_ivfflat",
						   indexoid, model->relation_name,
						   model->column_name);
}

void
ivfflat_model_destroy(IvfflatModel *model)
{
	pfree(model->relation_name);
	pfree(model->column_name);
	pfree(model->name);
	pfree(model);
}

bool
ivfflat_model_matches_relation(const IvfflatModel *model, Oid relid)
{
	List	   *ancestors;
	bool		matches;

	if (model->relid == relid)
		return true;
	if (!get_rel_relispartition(relid))
		return false;

	ancestors = get_partition_ancestors(relid);
	matches = list_member_oid(ancestors, model->relid);
	list_free(ancestors);
	return matches;
}

bool
ivfflat_model_can_model_relation(const IvfflatModel *model, Relation relation,
								 Oid relid, AttrNumber *attnum,
								 int *dimensions)
{
	const FormData_pg_attribute *attribute;

	if (model->relid == relid)
		*attnum = model->attnum;
	else
		*attnum = get_attnum(relid, model->column_name);

	if (*attnum < 1 || *attnum > RelationGetNumberOfAttributes(relation))
		return false;

	attribute = TupleDescAttr(RelationGetDescr(relation), *attnum - 1);
	if (attribute->attisdropped ||
		attribute->atttypid != model->opcintype ||
		attribute->atttypmod < 1 ||
		attribute->atttypmod > PGVECTOR_HYPO_MAX_DIMENSIONS)
		return false;

	*dimensions = attribute->atttypmod;
	return true;
}

static void
ivfflat_costestimate(PlannerInfo *root, IndexPath *path, double loop_count,
					 Cost *indexStartupCost, Cost *indexTotalCost,
					 Selectivity *indexSelectivity,
					 double *indexCorrelation, double *indexPages)
{
	IvfflatModel *model = registration_find(path->indexinfo->indexoid);
	GenericCosts costs;
	double		ratio;
	double		startup_pages;
	double		spc_seq_page_cost;
	int			ivfflat_probes;
	const double sequential_ratio = 0.5;

	if (model == NULL || path->indexorderbys == NIL)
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
	ivfflat_probes = pg_strtoint32(
		GetConfigOption("ivfflat.probes", false, false));
	ratio = ((double) Max(ivfflat_probes, 1)) / Max(model->lists, 1);
	ratio = Min(ratio, 1.0);

	get_tablespace_page_costs(path->indexinfo->reltablespace, NULL,
							  &spc_seq_page_cost);
	costs.indexTotalCost -= sequential_ratio * costs.numIndexPages *
		(costs.spc_random_page_cost - spc_seq_page_cost);
	costs.indexStartupCost = costs.indexTotalCost * ratio;

	startup_pages = costs.numIndexPages * ratio;
	if (startup_pages > path->indexinfo->rel->pages && ratio < 0.5)
	{
		costs.indexStartupCost -= (1 - sequential_ratio) * startup_pages *
			(costs.spc_random_page_cost - spc_seq_page_cost);
		costs.indexStartupCost -=
			(startup_pages - path->indexinfo->rel->pages) * spc_seq_page_cost;
	}

	*indexStartupCost = costs.indexStartupCost;
	*indexTotalCost = costs.indexTotalCost;
	*indexSelectivity = costs.indexSelectivity;
	*indexCorrelation = costs.indexCorrelation;
	*indexPages = costs.numIndexPages;
}

static List *
build_index_tlist(Relation relation, RelOptInfo *rel, AttrNumber attnum)
{
	const FormData_pg_attribute *attribute =
		TupleDescAttr(RelationGetDescr(relation), attnum - 1);
	Expr	   *indexvar = (Expr *) makeVar(
		rel->relid, attnum, attribute->atttypid, attribute->atttypmod,
		attribute->attcollation, 0);

	return list_make1(makeTargetEntry(indexvar, 1, NULL, false));
}

IndexOptInfo *
ivfflat_model_make_index(Relation relation, RelOptInfo *rel,
						 IvfflatModel *model, AttrNumber attnum,
						 int dimensions)
{
	IndexOptInfo *index = makeNode(IndexOptInfo);
	double		indexed_tuples = estimate_indexed_tuples(
		relation, attnum, rel->tuples, model->excludes_zero_vectors);

	index->indexoid = model->indexoid;
	index->reltablespace = rel->reltablespace;
	index->rel = rel;
	index->pages =
		estimate_ivfflat_pages(indexed_tuples, dimensions, model->lists);
	index->tuples = rel->tuples;
	index->tree_height = -1;
	index->ncolumns = 1;
	index->nkeycolumns = 1;
	index->indexkeys = (int *) palloc(sizeof(int));
	index->indexkeys[0] = attnum;
	index->indexcollations = (Oid *) palloc(sizeof(Oid));
	index->indexcollations[0] = InvalidOid;
	index->opfamily = (Oid *) palloc(sizeof(Oid));
	index->opfamily[0] = model->opfamily;
	index->opcintype = (Oid *) palloc(sizeof(Oid));
	index->opcintype[0] = model->opcintype;
	index->sortopfamily = NULL;
	index->reverse_sort = NULL;
	index->nulls_first = NULL;
	index->opclassoptions = (bytea **) palloc0(sizeof(bytea *));
	index->canreturn = (bool *) palloc(sizeof(bool));
	index->canreturn[0] = false;
	index->relam = model->relam;
	index->indexprs = NIL;
	index->indpred = NIL;
	index->indextlist = build_index_tlist(relation, rel, attnum);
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
	index->amcostestimate = ivfflat_costestimate;

	return index;
}

Oid
ivfflat_model_indexoid(const IvfflatModel *model)
{
	return model->indexoid;
}

Oid
ivfflat_model_relid(const IvfflatModel *model)
{
	return model->relid;
}

AttrNumber
ivfflat_model_attnum(const IvfflatModel *model)
{
	return model->attnum;
}

int32
ivfflat_model_lists(const IvfflatModel *model)
{
	return model->lists;
}

int
ivfflat_model_dimensions(const IvfflatModel *model)
{
	return model->dimensions;
}

BlockNumber
ivfflat_model_pages(const IvfflatModel *model)
{
	return model->pages;
}

const char *
ivfflat_model_name(const IvfflatModel *model)
{
	return model->name;
}
