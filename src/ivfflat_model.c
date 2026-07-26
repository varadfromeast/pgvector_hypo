#include "postgres.h"

#include <math.h>

#include "access/itup.h"
#include "access/table.h"
#include "catalog/namespace.h"
#include "catalog/partition.h"
#include "catalog/pg_class.h"
#include "catalog/pg_operator.h"
#include "catalog/pg_proc.h"
#include "catalog/pg_tablespace.h"
#include "catalog/pg_type.h"
#include "commands/defrem.h"
#include "commands/tablespace.h"
#include "miscadmin.h"
#include "nodes/makefuncs.h"
#include "nodes/nodeFuncs.h"
#include "optimizer/optimizer.h"
#include "optimizer/plancat.h"
#include "rewrite/rewriteManip.h"
#include "storage/bufpage.h"
#include "storage/lmgr.h"
#include "utils/builtins.h"
#include "utils/acl.h"
#include "utils/float.h"
#include "utils/guc.h"
#include "utils/lsyscache.h"
#include "utils/rel.h"
#include "utils/selfuncs.h"
#include "utils/spccache.h"
#include "utils/syscache.h"

#include "ivfflat_model.h"
#include "ivfflat_type.h"

#define PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE \
	MAXALIGN(sizeof(BlockNumber) + sizeof(uint16) + sizeof(uint16))

typedef struct CatalogTreeContext
{
	Relation	relation;
	Index		varno;
	bool		valid;
} CatalogTreeContext;

struct IvfflatModel
{
	Oid			indexoid;
	Oid			relid;
	Oid			index_tablespace;
	AttrNumber	attnum;
	const IvfflatType *type;
	int32		lists;
	int			dimensions;
	BlockNumber pages;
	bool		key_is_expression;
	char	   *key_serialized;
	char	   *predicate_serialized;
	char	   *relation_name;
	char	   *key_name;
	char	   *name;
};

static double
ceil_div_double(double numerator, double denominator)
{
	if (numerator <= 0)
		return 0;

	return ceil(numerator / denominator);
}

static double
estimate_tuple_pages(double indexed_tuples, int lists, Size items_per_page,
					 double dominant_fraction)
{
	double		tuples_per_list = Max(indexed_tuples, 0.0) / lists;
	double		pages_per_list;

	/*
	 * A most-common value more frequent than uniform list occupancy is a
	 * visible lower bound on cluster skew. Put that value in one list, then
	 * apply the existing unknown-occupancy model to the remaining lists.
	 */
	if (lists > 1 && indexed_tuples > 0 &&
		dominant_fraction > 1.0 / lists)
	{
		double		dominant_tuples =
			indexed_tuples * Min(dominant_fraction, 1.0);
		double		remaining_tuples =
			Max(indexed_tuples - dominant_tuples, 0.0);
		double		dominant_pages = Max(
			ceil_div_double(dominant_tuples, items_per_page), 1.0);

		return dominant_pages + estimate_tuple_pages(
			remaining_tuples, lists - 1, items_per_page, 0.0);
	}

	/* Physical builds allocate at least one entry page for every list. */
	if (tuples_per_list <= 0)
		return lists;

	/* No list can overflow when all tuples together fit on one page. */
	if (indexed_tuples <= items_per_page)
		return lists;

	/* A single list has no occupancy uncertainty. */
	if (lists == 1)
		return Max(ceil_div_double(tuples_per_list, items_per_page), 1.0);

	/* A Poisson approximation is stable for sparse list occupancy. */
	if (tuples_per_list < 30.0)
	{
		double		probability = exp(-tuples_per_list);
		double		expected = 0.0;
		int			upper = (int) ceil(tuples_per_list +
			10.0 * sqrt(tuples_per_list) + items_per_page);
		int			x;

		for (x = 0; x <= upper; x++)
		{
			double		item_pages = Max(
				ceil_div_double(x, items_per_page), 1.0);

			expected += probability * item_pages;
			probability *= tuples_per_list / (x + 1.0);
		}
		pages_per_list = expected;
	}
	else
	{
		double		capacity = (double) items_per_page;
		double		phase_mean =
			(capacity - 1.0) / (2.0 * capacity);
		double		phase_variance =
			(1.0 - 1.0 / (capacity * capacity)) / 12.0;
		double		phase_deviation =
			sqrt(lists * phase_variance);

		/*
		 * K-means cluster sizes are not binomial. What is unknown for page
		 * sizing is the phase of each list size against an integer page
		 * boundary. Model that phase as discrete uniform and retain one
		 * aggregate standard deviation of headroom for build-to-build center
		 * movement.
		 */
		return ceil(Max(
			indexed_tuples / capacity +
			lists * phase_mean +
			phase_deviation,
			(double) lists));
	}

	return ceil(lists * Max(pages_per_list, 1.0));
}

static BlockNumber
estimate_ivfflat_pages(double indexed_tuples, const IvfflatType *type,
					   int dimensions, int lists,
					   double dominant_fraction)
{
	Size		page_usable =
		BLCKSZ - SizeOfPageHeaderData - PGVECTOR_HYPO_IVFFLAT_OPAQUE_SIZE;
	IvfflatPageLayout layout = ivfflat_type_page_layout(type, dimensions);
	Size		list_items_per_page =
		Max(page_usable / layout.list_item_size, 1);
	Size		tuple_items_per_page =
		Max(page_usable / layout.tuple_item_size, 1);
	double		list_pages;
	double		tuple_pages;
	double		pages;

	/* PageAddItem cannot split an item or share free space across pages. */
	list_pages = ceil_div_double((double) lists, list_items_per_page);
	tuple_pages = estimate_tuple_pages(
		indexed_tuples, lists, tuple_items_per_page,
		dominant_fraction);
	pages = 1 + list_pages + tuple_pages;

	if (pages < 1)
		pages = 1;
	if (pages > MaxBlockNumber)
		pages = MaxBlockNumber;

	return (BlockNumber) pages;
}

static bool
catalog_tree_walker(Node *node, CatalogTreeContext *context)
{
	if (node == NULL || !context->valid)
		return !context->valid;

	switch (nodeTag(node))
	{
		case T_Var:
			{
				Var		   *var = (Var *) node;
				const FormData_pg_attribute *attribute;

				if (var->varlevelsup != 0 ||
					var->varno != context->varno ||
					var->varattno < 1 ||
					var->varattno >
					RelationGetNumberOfAttributes(context->relation))
				{
					context->valid = false;
					return true;
				}

				attribute = TupleDescAttr(
					RelationGetDescr(context->relation),
					var->varattno - 1);
				if (attribute->attisdropped ||
					var->vartype != attribute->atttypid ||
					var->vartypmod != attribute->atttypmod ||
					var->varcollid != attribute->attcollation)
				{
					context->valid = false;
					return true;
				}
				return false;
			}
		case T_Const:
			if (!SearchSysCacheExists1(
					TYPEOID,
					ObjectIdGetDatum(((Const *) node)->consttype)))
				context->valid = false;
			break;
		case T_FuncExpr:
			if (!SearchSysCacheExists1(
					PROCOID,
					ObjectIdGetDatum(((FuncExpr *) node)->funcid)))
				context->valid = false;
			break;
		case T_OpExpr:
		case T_DistinctExpr:
		case T_NullIfExpr:
			{
				OpExpr	   *expression = (OpExpr *) node;

				if (!SearchSysCacheExists1(
						OPEROID, ObjectIdGetDatum(expression->opno)) ||
					(OidIsValid(expression->opfuncid) &&
					 !SearchSysCacheExists1(
						 PROCOID,
						 ObjectIdGetDatum(expression->opfuncid))))
					context->valid = false;
				break;
			}
		case T_ScalarArrayOpExpr:
			{
				ScalarArrayOpExpr *expression =
					(ScalarArrayOpExpr *) node;

				if (!SearchSysCacheExists1(
						OPEROID, ObjectIdGetDatum(expression->opno)) ||
					(OidIsValid(expression->opfuncid) &&
					 !SearchSysCacheExists1(
						 PROCOID,
						 ObjectIdGetDatum(expression->opfuncid))))
					context->valid = false;
				break;
			}
		case T_RelabelType:
			if (!SearchSysCacheExists1(
					TYPEOID,
					ObjectIdGetDatum(
						((RelabelType *) node)->resulttype)))
				context->valid = false;
			break;
		case T_CoerceViaIO:
			if (!SearchSysCacheExists1(
					TYPEOID,
					ObjectIdGetDatum(
						((CoerceViaIO *) node)->resulttype)))
				context->valid = false;
			break;
		case T_CoerceToDomain:
			if (!SearchSysCacheExists1(
					TYPEOID,
					ObjectIdGetDatum(
						((CoerceToDomain *) node)->resulttype)))
				context->valid = false;
			break;
		case T_ArrayCoerceExpr:
			if (!SearchSysCacheExists1(
					TYPEOID,
					ObjectIdGetDatum(
						((ArrayCoerceExpr *) node)->resulttype)))
				context->valid = false;
			break;
		default:
			break;
	}

	if (!context->valid)
		return true;
	return expression_tree_walker(node, catalog_tree_walker, context);
}

static bool
catalog_tree_is_valid(Node *node, Relation relation, Index varno)
{
	CatalogTreeContext context = {
		relation,
		varno,
		true
	};

	(void) catalog_tree_walker(node, &context);
	return context.valid;
}

static bool
model_matches_relation(const IvfflatModel *model, Oid relid,
					   const List *ancestors)
{
	return model->relid == relid ||
		list_member_oid(ancestors, model->relid);
}

static Oid
resolve_index_tablespace(Relation relation)
{
	Oid			tablespace;

	/*
	 * Match DefineIndex(): an omitted TABLESPACE clause uses the current
	 * default index tablespace, not the heap relation's tablespace.
	 */
	tablespace = GetDefaultTablespace(
		relation->rd_rel->relpersistence,
		relation->rd_rel->relkind == RELKIND_PARTITIONED_TABLE);

	if (relation->rd_rel->relisshared)
		tablespace = GLOBALTABLESPACE_OID;
	else if (tablespace == GLOBALTABLESPACE_OID)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("only shared relations can be placed in pg_global tablespace")));

	if (OidIsValid(tablespace) &&
		tablespace != MyDatabaseTableSpace)
	{
		AclResult	aclresult = object_aclcheck(
			TableSpaceRelationId, tablespace, GetUserId(), ACL_CREATE);

		if (aclresult != ACLCHECK_OK)
			aclcheck_error(
				aclresult, OBJECT_TABLESPACE,
				get_tablespace_name(tablespace));
	}

	return tablespace;
}

IvfflatModel *
ivfflat_model_create(Oid relid, const char *column_name, Node *expression,
					 int32 lists, List *opclass_name, Node *predicate)
{
	IvfflatModel *model;
	Relation	relation;
	TupleDesc	tuple_description;
	Node	   *key;
	Oid			key_type;
	int32		key_typmod;
	IvfflatRowEstimate row_estimate;
	const char *key_name;

	if (lists < 1 || lists > PGVECTOR_HYPO_MAX_LISTS)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("lists must be between 1 and %d",
						PGVECTOR_HYPO_MAX_LISTS)));
	if ((column_name == NULL) == (expression == NULL))
		elog(ERROR, "hypothetical IVFFlat key has invalid shape");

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
	model->index_tablespace = resolve_index_tablespace(relation);
	model->lists = lists;
	model->key_is_expression = expression != NULL;
	tuple_description = RelationGetDescr(relation);

	if (expression == NULL)
	{
		const FormData_pg_attribute *attribute;

		model->attnum = get_attnum(relid, column_name);
		if (model->attnum == InvalidAttrNumber)
		{
			table_close(relation, AccessShareLock);
			ereport(ERROR,
					(errcode(ERRCODE_UNDEFINED_COLUMN),
					 errmsg("column \"%s\" does not exist", column_name)));
		}
		attribute = TupleDescAttr(
			tuple_description, model->attnum - 1);
		key = (Node *) makeVar(
			1, model->attnum, attribute->atttypid,
			attribute->atttypmod, attribute->attcollation, 0);
		key_name = column_name;
	}
	else
	{
		model->attnum = InvalidAttrNumber;
		key = expression;
		key_name = "expression";
		if (contain_mutable_functions_after_planning((Expr *) key))
		{
			table_close(relation, AccessShareLock);
			ereport(ERROR,
					(errcode(ERRCODE_INVALID_OBJECT_DEFINITION),
					 errmsg("functions in index expression must be marked IMMUTABLE")));
		}
	}

	if (!catalog_tree_is_valid(key, relation, 1) ||
		(predicate != NULL &&
		 !catalog_tree_is_valid(predicate, relation, 1)))
	{
		table_close(relation, AccessShareLock);
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_OBJECT_DEFINITION),
				 errmsg("hypothetical IVFFlat definition references invalid catalog objects")));
	}

	key_type = exprType(key);
	key_typmod = exprTypmod(key);
	model->type = ivfflat_type_resolve(
		key_type, get_am_oid("ivfflat", false), opclass_name);
	model->dimensions = ivfflat_type_dimensions(
		model->type, key_typmod, key_name);
	model->key_serialized = nodeToString(key);
	if (predicate != NULL)
		model->predicate_serialized = nodeToString(predicate);

	row_estimate = ivfflat_type_estimate_rows(
		model->type, relation, model->attnum,
		relation->rd_rel->reltuples);
	model->pages = estimate_ivfflat_pages(
		row_estimate.indexable_rows, model->type, model->dimensions,
		model->lists, row_estimate.dominant_fraction);
	model->relation_name = pstrdup(RelationGetRelationName(relation));
	model->key_name = pstrdup(key_name);

	table_close(relation, AccessShareLock);
	return model;
}

void
ivfflat_model_assign_identity(IvfflatModel *model, Oid indexoid)
{
	model->indexoid = indexoid;
	model->name = psprintf("<%u>pgvector_hypo_%s_%s_ivfflat",
						   indexoid, model->relation_name,
						   model->key_name);
}

static bool
map_registered_trees_with_relation(Relation relation,
								   Relation registered_relation,
								   RelOptInfo *rel,
								   IvfflatModel *model, Oid relid,
								   Node **key_result,
								   Node **predicate_result)
{
	Node	   *key;
	Node	   *predicate = NULL;

	key = stringToNode(model->key_serialized);
	if (model->predicate_serialized != NULL)
		predicate = stringToNode(model->predicate_serialized);

	if (!catalog_tree_is_valid(key, registered_relation, 1) ||
		(predicate != NULL &&
		 !catalog_tree_is_valid(predicate, registered_relation, 1)))
		return false;

	if (model->relid != relid)
	{
		List	   *mapped_key;

		mapped_key = map_partition_varattnos(
			list_make1(key), 1, relation, registered_relation);
		if (mapped_key == NIL)
			return false;
		key = (Node *) linitial(mapped_key);

		if (predicate != NULL)
		{
			List	   *mapped_predicate = map_partition_varattnos(
				list_make1(predicate), 1, relation,
				registered_relation);

			if (mapped_predicate == NIL)
				return false;
			predicate = (Node *) linitial(mapped_predicate);
		}
	}

	if (!catalog_tree_is_valid(key, relation, 1) ||
		(predicate != NULL &&
		 !catalog_tree_is_valid(predicate, relation, 1)))
		return false;

	if (rel->relid != 1)
	{
		ChangeVarNodes(key, 1, rel->relid, 0);
		if (predicate != NULL)
			ChangeVarNodes(predicate, 1, rel->relid, 0);
	}

	*key_result = key;
	*predicate_result = predicate;
	return true;
}

static bool
map_registered_trees(Relation relation, RelOptInfo *rel,
					 IvfflatModel *model, Oid relid,
					 Node **key_result, Node **predicate_result)
{
	Relation volatile registered_relation = NULL;
	bool		mapped = false;

	if (model->relid == relid)
		return map_registered_trees_with_relation(
			relation, relation, rel, model, relid,
			key_result, predicate_result);

	/*
	 * The planner already holds the queried leaf. Waiting here for its
	 * registered parent would invert PostgreSQL's parent-to-child DDL lock
	 * order. Fail closed when the parent lock is unavailable instead.
	 */
	if (!ConditionalLockRelationOid(model->relid, AccessShareLock))
		return false;

	PG_TRY();
	{
		registered_relation = try_table_open(model->relid, NoLock);
		if (registered_relation != NULL)
			mapped = map_registered_trees_with_relation(
				relation, registered_relation, rel, model, relid,
				key_result, predicate_result);
	}
	PG_FINALLY();
	{
		if (registered_relation != NULL)
			table_close(registered_relation, NoLock);
		UnlockRelationOid(model->relid, AccessShareLock);
	}
	PG_END_TRY();

	return mapped;
}

static List *
build_index_tlist(Node *key)
{
	return list_make1(
		makeTargetEntry((Expr *) copyObject(key), 1, NULL, false));
}

IndexOptInfo *
ivfflat_model_derive_index(PlannerInfo *root, Relation relation,
						   RelOptInfo *rel, IvfflatModel *model,
						   Oid relid, const List *ancestors)
{
	IndexOptInfo *index;
	Node	   *key;
	Node	   *predicate;
	List	   *predicate_list = NIL;
	AttrNumber	attnum;
	int			dimensions;
	IvfflatRowEstimate row_estimate;

	if (!model_matches_relation(model, relid, ancestors) ||
		!ivfflat_type_is_valid(model->type) ||
		(OidIsValid(model->index_tablespace) &&
		 !SearchSysCacheExists1(
			 TABLESPACEOID,
			 ObjectIdGetDatum(model->index_tablespace))) ||
		!map_registered_trees(
			relation, rel, model, relid, &key, &predicate))
		return NULL;

	if (model->key_is_expression)
	{
		List	   *prepared_key = (List *) eval_const_expressions(
			root, (Node *) list_make1(key));

		if (prepared_key == NIL)
			return NULL;
		key = (Node *) linitial(prepared_key);
		attnum = InvalidAttrNumber;
	}
	else
	{
		if (!IsA(key, Var))
			return NULL;
		attnum = ((Var *) key)->varattno;
	}

	if (!catalog_tree_is_valid(key, relation, rel->relid) ||
		!ivfflat_type_accepts(
			model->type, exprType(key), exprTypmod(key)))
		return NULL;

	dimensions = exprTypmod(key);
	if (dimensions != model->dimensions)
		return NULL;

	if (predicate != NULL)
	{
		Expr	   *prepared_predicate = (Expr *)
			eval_const_expressions(root, predicate);

		prepared_predicate =
			canonicalize_qual(prepared_predicate, false);
		predicate_list = make_ands_implicit(prepared_predicate);
	}

	row_estimate = ivfflat_type_estimate_rows(
		model->type, relation, attnum, rel->tuples);
	if (predicate_list != NIL)
		row_estimate.indexable_rows *= clauselist_selectivity(
			root, predicate_list, rel->relid, JOIN_INNER, NULL);

	index = makeNode(IndexOptInfo);
	index->indexoid = model->indexoid;
	index->reltablespace = model->index_tablespace;
	index->rel = rel;
	index->pages = estimate_ivfflat_pages(
		row_estimate.indexable_rows, model->type, dimensions,
		model->lists, predicate_list == NIL ?
		row_estimate.dominant_fraction : 0.0);
	/*
	 * PostgreSQL reports a full physical index with the base relation's tuple
	 * count even when the AM omits NULL or non-normalizable values. A partial
	 * physical index instead has its own measured tuple count.
	 */
	index->tuples = predicate_list == NIL ?
		rel->tuples : row_estimate.indexable_rows;
	index->tree_height = -1;
	index->ncolumns = 1;
	index->nkeycolumns = 1;
	index->indexkeys = (int *) palloc(sizeof(int));
	index->indexkeys[0] = attnum;
	index->indexcollations = (Oid *) palloc(sizeof(Oid));
	index->indexcollations[0] = exprCollation(key);
	index->opfamily = (Oid *) palloc(sizeof(Oid));
	index->opfamily[0] = ivfflat_type_opfamily(model->type);
	index->opcintype = (Oid *) palloc(sizeof(Oid));
	index->opcintype[0] = ivfflat_type_input_type(model->type);
	index->sortopfamily = NULL;
	index->reverse_sort = NULL;
	index->nulls_first = NULL;
	index->opclassoptions = (bytea **) palloc0(sizeof(bytea *));
	index->canreturn = (bool *) palloc(sizeof(bool));
	index->canreturn[0] = false;
	index->relam = ivfflat_type_access_method(model->type);
	index->indexprs = model->key_is_expression ?
		list_make1(key) : NIL;
	index->indpred = predicate_list;
	index->indextlist = build_index_tlist(key);
	index->indrestrictinfo = NIL;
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

	return index;
}

void
ivfflat_model_costestimate(IvfflatModel *model, PlannerInfo *root,
						   IndexPath *path, double loop_count,
						   Cost *indexStartupCost, Cost *indexTotalCost,
						   Selectivity *indexSelectivity,
						   double *indexCorrelation, double *indexPages)
{
	GenericCosts costs;
	double		ratio;
	double		startup_pages;
	double		spc_seq_page_cost;
	int			ivfflat_probes;
	const char *probes_setting;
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
	probes_setting = GetConfigOption(
		"ivfflat.probes", true, false);
	ivfflat_probes = probes_setting == NULL ?
		1 : pg_strtoint32(probes_setting);
	if (ivfflat_probes < 1 ||
		ivfflat_probes > PGVECTOR_HYPO_MAX_LISTS)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("%d is outside the valid range for parameter \"ivfflat.probes\" (1 .. %d)",
						ivfflat_probes, PGVECTOR_HYPO_MAX_LISTS)));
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
		costs.indexStartupCost -=
			(1 - sequential_ratio) * startup_pages *
			(costs.spc_random_page_cost - spc_seq_page_cost);
		costs.indexStartupCost -=
			(startup_pages - path->indexinfo->rel->pages) *
			spc_seq_page_cost;
	}

	*indexStartupCost = costs.indexStartupCost;
	*indexTotalCost = costs.indexTotalCost;
	*indexSelectivity = costs.indexSelectivity;
	*indexCorrelation = costs.indexCorrelation;
	*indexPages = costs.numIndexPages;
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
