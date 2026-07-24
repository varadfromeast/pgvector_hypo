#include "postgres.h"

#include "access/transam.h"
#include "catalog/namespace.h"
#include "catalog/pg_class.h"
#include "commands/defrem.h"
#include "miscadmin.h"
#include "nodes/parsenodes.h"
#include "parser/parser.h"
#include "parser/parse_utilcmd.h"
#include "tcop/tcopprot.h"
#include "utils/memutils.h"
#include "utils/regproc.h"
#include "utils/syscache.h"

#include "registration.h"

typedef struct RegistrationRequest
{
	Oid			relid;
	const char *column_name;
	int32		lists;
	const char *opclass_name;
} RegistrationRequest;

typedef struct RegistrationRegistry
{
	MemoryContext context;
	List	   *models;
	Oid			next_fake_oid;
} RegistrationRegistry;

static RegistrationRegistry registry = {
	NULL,
	NIL,
	FirstNormalObjectId - 1
};

void
registration_initialize(void)
{
	if (registry.context == NULL)
		registry.context = AllocSetContextCreate(
			TopMemoryContext, "pgvector_hypo registrations",
			ALLOCSET_DEFAULT_SIZES);
}

IvfflatModel *
registration_find(Oid indexoid)
{
	ListCell   *cell;

	foreach(cell, registry.models)
	{
		IvfflatModel *model = lfirst(cell);

		if (ivfflat_model_indexoid(model) == indexoid)
			return model;
	}

	return NULL;
}

static Oid
allocate_fake_oid(void)
{
	Oid			candidate;
	uint32		attempt;

	for (attempt = 0;
		 attempt < FirstNormalObjectId - FirstGenbkiObjectId;
		 attempt++)
	{
		CHECK_FOR_INTERRUPTS();
		candidate = registry.next_fake_oid--;
		if (registry.next_fake_oid < FirstGenbkiObjectId)
			registry.next_fake_oid = FirstNormalObjectId - 1;

		if (!SearchSysCacheExists1(RELOID, ObjectIdGetDatum(candidate)) &&
			registration_find(candidate) == NULL)
			return candidate;
	}

	ereport(ERROR,
			(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
			 errmsg("no fake OIDs are available for hypothetical indexes"),
			 errhint("Drop hypothetical indexes or reset the session registry.")));
	pg_unreachable();
}

static RegistrationResult
register_request(const RegistrationRequest *request)
{
	MemoryContext old_context;
	IvfflatModel *model;
	RegistrationResult result;

	registration_initialize();
	old_context = MemoryContextSwitchTo(registry.context);
	PG_TRY();
	{
		model = ivfflat_model_create(
			request->relid, request->column_name, request->lists,
			request->opclass_name);
		ivfflat_model_assign_identity(model, allocate_fake_oid());
		registry.models = lcons(model, registry.models);
		result.indexoid = ivfflat_model_indexoid(model);
		result.indexname = ivfflat_model_name(model);
	}
	PG_CATCH();
	{
		MemoryContextSwitchTo(old_context);
		PG_RE_THROW();
	}
	PG_END_TRY();
	MemoryContextSwitchTo(old_context);

	return result;
}

static int32
get_ivfflat_lists(List *options)
{
	ListCell   *cell;
	int32		lists = 100;
	bool		found = false;

	foreach(cell, options)
	{
		DefElem    *option = (DefElem *) lfirst(cell);

		if (strcmp(option->defname, "lists") != 0)
			ereport(ERROR,
					(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
					 errmsg("unsupported ivfflat option \"%s\"",
							option->defname)));
		if (found)
			ereport(ERROR,
					(errcode(ERRCODE_SYNTAX_ERROR),
					 errmsg("option \"lists\" specified more than once")));

		lists = defGetInt32(option);
		found = true;
	}

	return lists;
}

static RegistrationRequest
parse_registration(const char *sql)
{
	List	   *parse_trees = pg_parse_query(sql);
	RawStmt    *raw_statement;
	IndexStmt  *statement;
	IndexElem  *element;
	RegistrationRequest request = {
		InvalidOid,
		NULL,
		100,
		"vector_l2_ops"
	};

	if (list_length(parse_trees) != 1)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only one CREATE INDEX statement is supported")));

	raw_statement = linitial_node(RawStmt, parse_trees);
	if (!IsA(raw_statement->stmt, IndexStmt))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only CREATE INDEX statements are supported")));

	statement = (IndexStmt *) raw_statement->stmt;
	request.relid =
		RangeVarGetRelid(statement->relation, AccessShareLock, false);
	statement = transformIndexStmt(request.relid, statement, sql);

	if (statement->unique || statement->primary || statement->isconstraint)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("unique and constraint indexes are not supported")));
	if (statement->accessMethod == NULL ||
		strcmp(statement->accessMethod, "ivfflat") != 0)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only ivfflat indexes are supported")));
	if (list_length(statement->indexParams) != 1 ||
		statement->indexIncludingParams != NIL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("only single-column indexes are supported")));
	if (statement->whereClause != NULL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("partial indexes are not supported")));

	element = linitial_node(IndexElem, statement->indexParams);
	if (element->name == NULL || element->expr != NULL)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("expression indexes are not supported")));
	if (element->collation != NIL ||
		element->ordering != SORTBY_DEFAULT ||
		element->nulls_ordering != SORTBY_NULLS_DEFAULT)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("collation and ordering options are not supported")));

	request.column_name = element->name;
	if (element->opclass != NIL)
		request.opclass_name = NameListToString(element->opclass);
	request.lists = get_ivfflat_lists(statement->options);
	return request;
}

RegistrationResult
registration_from_sql(const char *sql)
{
	RegistrationRequest request = parse_registration(sql);

	return register_request(&request);
}

bool
registration_drop(Oid indexoid)
{
	IvfflatModel *model = registration_find(indexoid);

	if (model == NULL)
		return false;

	registry.models = list_delete_ptr(registry.models, model);
	ivfflat_model_destroy(model);
	return true;
}

void
registration_reset(void)
{
	if (registry.context != NULL)
		MemoryContextReset(registry.context);
	registry.models = NIL;
	registry.next_fake_oid = FirstNormalObjectId - 1;
}

bool
registration_add_relation_indexes(Relation relation, RelOptInfo *rel, Oid relid)
{
	ListCell   *cell;
	bool		added = false;

	foreach(cell, registry.models)
	{
		IvfflatModel *model = lfirst(cell);
		AttrNumber	attnum;
		int			dimensions;

		if (!ivfflat_model_matches_relation(model, relid))
			continue;
		if (!ivfflat_model_can_model_relation(
				model, relation, relid, &attnum, &dimensions))
			continue;

		rel->indexlist = lappend(
			rel->indexlist,
			ivfflat_model_make_index(
				relation, rel, model, attnum, dimensions));
		added = true;
	}

	return added;
}

List *
registration_all(void)
{
	return registry.models;
}
