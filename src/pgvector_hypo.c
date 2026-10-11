#include "postgres.h"

#include "access/table.h"
#include "catalog/pg_class.h"
#include "commands/explain.h"
#include "fmgr.h"
#include "funcapi.h"
#include "miscadmin.h"
#include "optimizer/plancat.h"
#include "optimizer/planner.h"
#include "tcop/utility.h"
#include "utils/builtins.h"
#include "utils/guc.h"
#include "utils/rel.h"

#include "planning_safety.h"
#include "registration.h"

PG_MODULE_MAGIC;

#if PG_VERSION_NUM < 160000 || PG_VERSION_NUM >= 170000
#error "pgvector_hypo currently targets PostgreSQL 16 only"
#endif

static bool pgvector_hypo_enabled = true;
static ProcessUtility_hook_type previous_process_utility_hook = NULL;
static planner_hook_type previous_planner_hook = NULL;
static get_relation_info_hook_type previous_relation_info_hook = NULL;
static explain_get_index_name_hook_type previous_index_name_hook = NULL;

void		_PG_init(void);
void		_PG_fini(void);

PG_FUNCTION_INFO_V1(pgvector_hypo_create_index);
PG_FUNCTION_INFO_V1(pgvector_hypo_drop_index);
PG_FUNCTION_INFO_V1(pgvector_hypo_reset);
PG_FUNCTION_INFO_V1(pgvector_hypo_list);

static void
pgvector_hypo_process_utility(PlannedStmt *statement,
							  const char *query_string,
							  bool read_only_tree,
							  ProcessUtilityContext context,
							  ParamListInfo params,
							  QueryEnvironment *query_environment,
							  DestReceiver *destination,
							  QueryCompletion *completion)
{
	PlanningSafetySnapshot snapshot =
		planning_safety_enter_utility(statement);

	PG_TRY();
	{
		if (previous_process_utility_hook != NULL)
			previous_process_utility_hook(
				statement, query_string, read_only_tree, context, params,
				query_environment, destination, completion);
		else
			standard_ProcessUtility(
				statement, query_string, read_only_tree, context, params,
				query_environment, destination, completion);
	}
	PG_FINALLY();
	{
		planning_safety_leave_utility(snapshot);
	}
	PG_END_TRY();
}

static PlannedStmt *
pgvector_hypo_planner(Query *parse, const char *query_string,
					  int cursor_options, ParamListInfo bound_params)
{
	PlannedStmt *result;

	planning_safety_enter_planner();
	PG_TRY();
	{
		if (previous_planner_hook != NULL)
			result = previous_planner_hook(
				parse, query_string, cursor_options, bound_params);
		else
			result = standard_planner(
				parse, query_string, cursor_options, bound_params);
	}
	PG_FINALLY();
	{
		planning_safety_leave_planner();
	}
	PG_END_TRY();
	return result;
}

static void
pgvector_hypo_get_relation_info(PlannerInfo *root, Oid relation_oid,
								bool inherited_parent, RelOptInfo *rel)
{
	if (planning_safety_admits_candidate(pgvector_hypo_enabled))
	{
		Relation	relation = table_open(relation_oid, AccessShareLock);

		if (relation->rd_rel->relkind == RELKIND_RELATION ||
			relation->rd_rel->relkind == RELKIND_MATVIEW)
		{
			RelOptInfo *saved_relation;

			/*
			 * PostgreSQL invokes this hook before build_simple_rel() publishes
			 * the current RelOptInfo. Predicate selectivity needs that lookup,
			 * so lend the in-progress relation to our derivation and restore
			 * the planner array before chaining the hook.
			 */
			Assert(rel->relid > 0 &&
				   rel->relid < root->simple_rel_array_size);
			saved_relation = root->simple_rel_array[rel->relid];
			Assert(saved_relation == NULL || saved_relation == rel);
			root->simple_rel_array[rel->relid] = rel;
			PG_TRY();
			{
				(void) registration_add_relation_indexes(
					relation, root, rel, relation_oid);
			}
			PG_FINALLY();
			{
				root->simple_rel_array[rel->relid] = saved_relation;
			}
			PG_END_TRY();
		}
		table_close(relation, AccessShareLock);
	}

	if (previous_relation_info_hook != NULL)
		previous_relation_info_hook(
			root, relation_oid, inherited_parent, rel);
}

static const char *
pgvector_hypo_get_index_name(Oid index_oid)
{
	const char *name;

	if (!planning_safety_admits_name(pgvector_hypo_enabled))
	{
		if (previous_index_name_hook != NULL)
			return previous_index_name_hook(index_oid);
		return NULL;
	}

	name = registration_name(index_oid);
	if (name != NULL)
		return name;
	if (previous_index_name_hook != NULL)
		return previous_index_name_hook(index_oid);
	return NULL;
}

void
_PG_init(void)
{
	DefineCustomBoolVariable(
		"pgvector_hypo.enabled",
		"Enables hypothetical pgvector indexes.",
		NULL,
		&pgvector_hypo_enabled,
		true,
		PGC_USERSET,
		0,
		NULL,
		NULL,
		NULL);

	previous_process_utility_hook = ProcessUtility_hook;
	ProcessUtility_hook = pgvector_hypo_process_utility;
	previous_planner_hook = planner_hook;
	planner_hook = pgvector_hypo_planner;
	previous_relation_info_hook = get_relation_info_hook;
	get_relation_info_hook = pgvector_hypo_get_relation_info;
	previous_index_name_hook = explain_get_index_name_hook;
	explain_get_index_name_hook = pgvector_hypo_get_index_name;
	registration_initialize();
}

void
_PG_fini(void)
{
	ProcessUtility_hook = previous_process_utility_hook;
	planner_hook = previous_planner_hook;
	get_relation_info_hook = previous_relation_info_hook;
	explain_get_index_name_hook = previous_index_name_hook;
}

static void
return_registration_result(FunctionCallInfo fcinfo, RegistrationResult result)
{
	ReturnSetInfo *return_info = (ReturnSetInfo *) fcinfo->resultinfo;
	Tuplestorestate *tuple_store;
	TupleDesc	tuple_description;
	MemoryContext old_context;
	Datum		values[2];
	bool		nulls[2] = {false, false};

	if (return_info == NULL || !IsA(return_info, ReturnSetInfo))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("set-valued function called in context that cannot accept a set")));
	if (!(return_info->allowedModes & SFRM_Materialize))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("materialize mode required, but it is not allowed in this context")));

	old_context =
		MemoryContextSwitchTo(return_info->econtext->ecxt_per_query_memory);
	tuple_description = CreateTemplateTupleDesc(2);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 1, "indexrelid", OIDOID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 2, "indexname", TEXTOID, -1, 0);
	tuple_store = tuplestore_begin_heap(true, false, work_mem);
	values[0] = ObjectIdGetDatum(result.indexoid);
	values[1] = CStringGetTextDatum(result.indexname);
	tuplestore_putvalues(
		tuple_store, tuple_description, values, nulls);
	return_info->returnMode = SFRM_Materialize;
	return_info->setResult = tuple_store;
	return_info->setDesc = tuple_description;
	MemoryContextSwitchTo(old_context);
}

Datum
pgvector_hypo_create_index(PG_FUNCTION_ARGS)
{
	RegistrationResult result = registration_from_sql(
		text_to_cstring(PG_GETARG_TEXT_PP(0)));

	return_registration_result(fcinfo, result);
	PG_RETURN_NULL();
}

Datum
pgvector_hypo_drop_index(PG_FUNCTION_ARGS)
{
	PG_RETURN_BOOL(registration_drop(PG_GETARG_OID(0)));
}

Datum
pgvector_hypo_reset(PG_FUNCTION_ARGS)
{
	registration_reset();
	PG_RETURN_VOID();
}

typedef struct RegistrationListContext
{
	Tuplestorestate *tuple_store;
	TupleDesc	tuple_description;
} RegistrationListContext;

static void
put_registration_info(const RegistrationInfo *info, void *context)
{
	RegistrationListContext *list_context = context;
	Datum		values[7];
	bool		nulls[7] = {false, false, false, false, false, false, false};

	values[0] = ObjectIdGetDatum(info->indexoid);
	values[1] = ObjectIdGetDatum(info->relid);
	values[2] = Int16GetDatum(info->attnum);
	values[3] = Int32GetDatum(info->lists);
	values[4] = Int32GetDatum(info->dimensions);
	values[5] = Int64GetDatum((int64) info->pages);
	values[6] = CStringGetTextDatum(info->name);
	tuplestore_putvalues(
		list_context->tuple_store, list_context->tuple_description,
		values, nulls);
}

Datum
pgvector_hypo_list(PG_FUNCTION_ARGS)
{
	ReturnSetInfo *return_info = (ReturnSetInfo *) fcinfo->resultinfo;
	Tuplestorestate *tuple_store;
	TupleDesc	tuple_description;
	MemoryContext old_context;
	RegistrationListContext list_context;

	if (return_info == NULL || !IsA(return_info, ReturnSetInfo))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("set-valued function called in context that cannot accept a set")));
	if (!(return_info->allowedModes & SFRM_Materialize))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("materialize mode required, but it is not allowed in this context")));

	old_context =
		MemoryContextSwitchTo(return_info->econtext->ecxt_per_query_memory);
	tuple_description = CreateTemplateTupleDesc(7);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 1, "indexoid", OIDOID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 2, "tableoid", OIDOID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 3, "attnum", INT2OID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 4, "lists", INT4OID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 5, "dimensions", INT4OID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 6, "pages", INT8OID, -1, 0);
	TupleDescInitEntry(
		tuple_description, (AttrNumber) 7, "name", TEXTOID, -1, 0);
	tuple_store = tuplestore_begin_heap(true, false, work_mem);

	list_context.tuple_store = tuple_store;
	list_context.tuple_description = tuple_description;
	registration_visit(put_registration_info, &list_context);

	return_info->returnMode = SFRM_Materialize;
	return_info->setResult = tuple_store;
	return_info->setDesc = tuple_description;
	MemoryContextSwitchTo(old_context);
	PG_RETURN_NULL();
}
