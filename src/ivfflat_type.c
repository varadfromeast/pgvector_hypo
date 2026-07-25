#include "postgres.h"

#include "access/htup_details.h"
#include "access/itup.h"
#include "catalog/namespace.h"
#include "catalog/pg_opclass.h"
#include "catalog/pg_type.h"
#include "commands/extension.h"
#include "storage/bufpage.h"
#include "utils/lsyscache.h"
#include "utils/syscache.h"

#include "ivfflat_type.h"

#define PGVECTOR_HYPO_DATUM_HEADER_SIZE \
	(sizeof(int32) + sizeof(int16) + sizeof(int16))
#define PGVECTOR_HYPO_IVFFLAT_LIST_HEADER_SIZE \
	(sizeof(BlockNumber) + sizeof(BlockNumber))

struct IvfflatType
{
	const char *name;
	Size		component_size;
	int			max_dimensions;
	const char *const *supported_opclasses;
	int			supported_opclass_count;
};

static const char *const vector_opclasses[] = {
	"vector_l2_ops",
	"vector_ip_ops",
	"vector_cosine_ops"
};

static const char *const halfvec_opclasses[] = {
	"halfvec_l2_ops"
};

static const IvfflatType vector_type = {
	"vector",
	sizeof(float),
	2000,
	vector_opclasses,
	lengthof(vector_opclasses)
};

static const IvfflatType halfvec_type = {
	"halfvec",
	sizeof(uint16),
	4000,
	halfvec_opclasses,
	lengthof(halfvec_opclasses)
};

static Oid
pgvector_type_oid(const char *name)
{
	Oid			extension_oid = get_extension_oid("vector", false);
	Oid			namespace_oid = get_extension_schema(extension_oid);

	return GetSysCacheOid2(TYPENAMENSP, Anum_pg_type_oid,
						   CStringGetDatum(name), ObjectIdGetDatum(namespace_oid));
}

static bool
supports_opclass(const IvfflatType *type, const char *opclass_name)
{
	int			i;

	for (i = 0; i < type->supported_opclass_count; i++)
	{
		if (strcmp(type->supported_opclasses[i], opclass_name) == 0)
			return true;
	}
	return false;
}

const IvfflatType *
ivfflat_type_resolve(Oid attribute_type, Oid opclass,
						Oid opclass_input_type)
{
	const IvfflatType *type = NULL;
	HeapTuple	opclass_tuple;
	const char *opclass_name;

	if (attribute_type == pgvector_type_oid("vector"))
		type = &vector_type;
	else if (attribute_type == pgvector_type_oid("halfvec"))
		type = &halfvec_type;

	if (type == NULL || attribute_type != opclass_input_type)
		ereport(ERROR,
				(errcode(ERRCODE_DATATYPE_MISMATCH),
				 errmsg("only fixed-dimension vector or halfvec columns are supported")));

	opclass_tuple = SearchSysCache1(CLAOID, ObjectIdGetDatum(opclass));
	if (!HeapTupleIsValid(opclass_tuple))
		elog(ERROR, "cache lookup failed for operator class %u", opclass);
	opclass_name = NameStr(((Form_pg_opclass) GETSTRUCT(opclass_tuple))->opcname);
	if (!supports_opclass(type, opclass_name))
	{
		char *unsupported_name = pstrdup(opclass_name);

		ReleaseSysCache(opclass_tuple);
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("operator class \"%s\" is not supported", unsupported_name)));
	}
	ReleaseSysCache(opclass_tuple);

	return type;
}

int
ivfflat_type_dimensions(const IvfflatType *type, int32 typmod,
						 const char *column_name)
{
	if (typmod < 1)
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("column \"%s\" must have %s dimensions",
						column_name, type->name)));
	if (typmod > type->max_dimensions)
		ereport(ERROR,
				(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
				 errmsg("column cannot have more than %d dimensions for ivfflat index",
						type->max_dimensions)));
	return typmod;
}

bool
ivfflat_type_accepts(const IvfflatType *type, Oid attribute_type, int32 typmod)
{
	return attribute_type == pgvector_type_oid(type->name) &&
		typmod >= 1 && typmod <= type->max_dimensions;
}

IvfflatPageLayout
ivfflat_type_page_layout(const IvfflatType *type, int dimensions)
{
	IvfflatPageLayout layout;
	Size		datum_size = PGVECTOR_HYPO_DATUM_HEADER_SIZE +
		type->component_size * dimensions;

	/* PageAddItem aligns each complete list or index tuple independently. */
	layout.list_item_size =
		MAXALIGN(PGVECTOR_HYPO_IVFFLAT_LIST_HEADER_SIZE + datum_size) +
		sizeof(ItemIdData);
	layout.tuple_item_size =
		MAXALIGN(IndexInfoFindDataOffset(0) + datum_size) +
		sizeof(ItemIdData);
	return layout;
}
