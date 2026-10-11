#include "postgres.h"

#include <math.h>

#include "access/htup_details.h"
#include "access/itup.h"
#include "catalog/dependency.h"
#include "catalog/namespace.h"
#include "catalog/pg_am.h"
#include "catalog/pg_class.h"
#include "catalog/pg_opclass.h"
#include "catalog/pg_opfamily.h"
#include "catalog/pg_proc.h"
#include "catalog/pg_statistic.h"
#include "catalog/pg_type.h"
#include "catalog/pg_type_d.h"
#include "commands/extension.h"
#include "commands/defrem.h"
#include "storage/bufpage.h"
#include "utils/builtins.h"
#include "utils/fmgrprotos.h"
#include "utils/lsyscache.h"
#include "utils/memutils.h"
#include "utils/rel.h"
#include "utils/syscache.h"
#include "utils/varbit.h"

#include "ivfflat_type.h"

#define PGVECTOR_HYPO_DATUM_HEADER_SIZE \
	(sizeof(int32) + sizeof(int16) + sizeof(int16))
#define PGVECTOR_HYPO_IVFFLAT_LIST_HEADER_SIZE \
	(sizeof(BlockNumber) + sizeof(BlockNumber))
#define PGVECTOR_HYPO_IVFFLAT_MAX_SUPPORT_PROC 5

#define IVFFLAT_PROC_BIT(procnum) (1U << ((procnum) - 1))

typedef enum IvfflatStorageKind
{
	IVFFLAT_STORAGE_VECTOR,
	IVFFLAT_STORAGE_HALFVEC,
	IVFFLAT_STORAGE_BIT
} IvfflatStorageKind;

typedef struct IvfflatTypeSpec
{
	IvfflatStorageKind storage_kind;
	const char *type_name;
	const char *opclass_name;
	Size		component_size;
	int			max_dimensions;
	uint32		support_proc_mask;
} IvfflatTypeSpec;

struct IvfflatType
{
	const IvfflatTypeSpec *spec;
	Oid			extension;
	Oid			extension_schema;
	Oid			access_method;
	Oid			input_type;
	Oid			opclass;
	Oid			opfamily;
	Oid			support_procs[PGVECTOR_HYPO_IVFFLAT_MAX_SUPPORT_PROC];
};

static const IvfflatTypeSpec supported_types[] = {
	{
		IVFFLAT_STORAGE_VECTOR,
		"vector",
		"vector_l2_ops",
		sizeof(float),
		2000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(3)
	},
	{
		IVFFLAT_STORAGE_VECTOR,
		"vector",
		"vector_ip_ops",
		sizeof(float),
		2000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(3) |
			IVFFLAT_PROC_BIT(4)
	},
	{
		IVFFLAT_STORAGE_VECTOR,
		"vector",
		"vector_cosine_ops",
		sizeof(float),
		2000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(2) |
			IVFFLAT_PROC_BIT(3) | IVFFLAT_PROC_BIT(4)
	},
	{
		IVFFLAT_STORAGE_HALFVEC,
		"halfvec",
		"halfvec_l2_ops",
		sizeof(uint16),
		4000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(3) |
			IVFFLAT_PROC_BIT(5)
	},
	{
		IVFFLAT_STORAGE_HALFVEC,
		"halfvec",
		"halfvec_ip_ops",
		sizeof(uint16),
		4000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(3) |
			IVFFLAT_PROC_BIT(4) | IVFFLAT_PROC_BIT(5)
	},
	{
		IVFFLAT_STORAGE_HALFVEC,
		"halfvec",
		"halfvec_cosine_ops",
		sizeof(uint16),
		4000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(2) |
			IVFFLAT_PROC_BIT(3) | IVFFLAT_PROC_BIT(4) |
			IVFFLAT_PROC_BIT(5)
	},
	{
		IVFFLAT_STORAGE_BIT,
		"bit",
		"bit_hamming_ops",
		0,
		64000,
		IVFFLAT_PROC_BIT(1) | IVFFLAT_PROC_BIT(3) |
			IVFFLAT_PROC_BIT(5)
	}
};

static Oid
pgvector_type_oid(Oid extension, Oid extension_schema, const char *name)
{
	Oid			type_oid;

	type_oid = GetSysCacheOid2(TYPENAMENSP, Anum_pg_type_oid,
							  CStringGetDatum(name),
							  ObjectIdGetDatum(extension_schema));
	if (!OidIsValid(type_oid) ||
		getExtensionOfObject(TypeRelationId, type_oid) != extension)
		return InvalidOid;

	return type_oid;
}

static Oid
resolve_opclass(Oid attribute_type, Oid access_method, List *opclass_name)
{
	char	   *access_method_name = get_am_name(access_method);
	Oid			opclass;

	if (access_method_name == NULL)
		ereport(ERROR,
				(errcode(ERRCODE_UNDEFINED_OBJECT),
				 errmsg("access method with OID %u does not exist",
						access_method)));

	if (opclass_name != NIL)
		return ResolveOpClass(opclass_name, attribute_type,
							  access_method_name, access_method);

	opclass = GetDefaultOpClass(attribute_type, access_method);
	if (!OidIsValid(opclass))
	{
		char	   *attribute_name = format_type_be(attribute_type);

		ereport(ERROR,
				(errcode(ERRCODE_UNDEFINED_OBJECT),
				 errmsg("data type %s has no default operator class for access method \"%s\"",
						attribute_name, access_method_name),
				 errhint("You must specify an operator class for the index or define a default operator class for the data type.")));
	}

	return opclass;
}

static bool
support_procs_match(const IvfflatType *type, bool check_extension_membership)
{
	int			procnum;

	for (procnum = 1;
		 procnum <= PGVECTOR_HYPO_IVFFLAT_MAX_SUPPORT_PROC;
		 procnum++)
	{
		Oid			proc = get_opfamily_proc(
			type->opfamily, type->input_type, type->input_type, procnum);

		if (proc != type->support_procs[procnum - 1])
			return false;
		if (check_extension_membership && OidIsValid(proc) &&
			getExtensionOfObject(ProcedureRelationId, proc) !=
			type->extension)
			return false;
	}

	return true;
}

static bool
has_expected_support_procs(IvfflatType *type)
{
	uint32		mask = 0;
	int			procnum;

	for (procnum = 1;
		 procnum <= PGVECTOR_HYPO_IVFFLAT_MAX_SUPPORT_PROC;
		 procnum++)
	{
		Oid			proc = get_opfamily_proc(
			type->opfamily, type->input_type, type->input_type, procnum);

		type->support_procs[procnum - 1] = proc;
		if (OidIsValid(proc))
		{
			mask |= IVFFLAT_PROC_BIT(procnum);
			if (getExtensionOfObject(ProcedureRelationId, proc) !=
				type->extension)
				return false;
		}
	}

	return mask == type->spec->support_proc_mask;
}

static const IvfflatTypeSpec *
find_type_spec(Oid attribute_type, Oid vector_type, Oid halfvec_type,
			   const char *opclass_name)
{
	IvfflatStorageKind storage_kind;
	int			i;

	if (attribute_type == vector_type)
		storage_kind = IVFFLAT_STORAGE_VECTOR;
	else if (attribute_type == halfvec_type)
		storage_kind = IVFFLAT_STORAGE_HALFVEC;
	else if (attribute_type == BITOID)
		storage_kind = IVFFLAT_STORAGE_BIT;
	else
		return NULL;

	for (i = 0; i < lengthof(supported_types); i++)
	{
		const IvfflatTypeSpec *spec = &supported_types[i];

		if (spec->storage_kind == storage_kind &&
			strcmp(spec->opclass_name, opclass_name) == 0)
			return spec;
	}

	return NULL;
}

const IvfflatType *
ivfflat_type_resolve(Oid attribute_type, Oid access_method,
					 List *opclass_name)
{
	IvfflatType *type;
	const IvfflatTypeSpec *spec;
	Form_pg_opclass opclass_form;
	HeapTuple	opclass_tuple;
	Oid			extension;
	Oid			extension_schema;
	Oid			vector_type;
	Oid			halfvec_type;
	Oid			opclass;
	char	   *resolved_opclass_name;

	extension = get_extension_oid("vector", false);
	extension_schema = get_extension_schema(extension);
	vector_type = pgvector_type_oid(
		extension, extension_schema, "vector");
	halfvec_type = pgvector_type_oid(
		extension, extension_schema, "halfvec");
	opclass = resolve_opclass(
		attribute_type, access_method, opclass_name);

	opclass_tuple = SearchSysCache1(CLAOID, ObjectIdGetDatum(opclass));
	if (!HeapTupleIsValid(opclass_tuple))
		elog(ERROR, "cache lookup failed for operator class %u", opclass);
	opclass_form = (Form_pg_opclass) GETSTRUCT(opclass_tuple);
	resolved_opclass_name = pstrdup(NameStr(opclass_form->opcname));
	spec = find_type_spec(
		attribute_type, vector_type, halfvec_type, resolved_opclass_name);

	if (attribute_type == VARBITOID)
	{
		ReleaseSysCache(opclass_tuple);
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("type not supported for ivfflat index")));
	}

	if (spec == NULL ||
		opclass_form->opcmethod != access_method ||
		opclass_form->opcnamespace != extension_schema ||
		opclass_form->opcintype != attribute_type ||
		OidIsValid(opclass_form->opckeytype) ||
		getExtensionOfObject(AccessMethodRelationId, access_method) !=
		extension ||
		getExtensionOfObject(OperatorClassRelationId, opclass) != extension ||
		getExtensionOfObject(OperatorFamilyRelationId,
							 opclass_form->opcfamily) != extension)
	{
		ReleaseSysCache(opclass_tuple);
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("operator class \"%s\" is not supported",
						resolved_opclass_name)));
	}

	type = palloc0(sizeof(IvfflatType));
	type->spec = spec;
	type->extension = extension;
	type->extension_schema = extension_schema;
	type->access_method = access_method;
	type->input_type = opclass_form->opcintype;
	type->opclass = opclass;
	type->opfamily = opclass_form->opcfamily;
	ReleaseSysCache(opclass_tuple);

	if (!has_expected_support_procs(type))
		ereport(ERROR,
				(errcode(ERRCODE_FEATURE_NOT_SUPPORTED),
				 errmsg("operator class \"%s\" is not a supported pgvector IVFFlat operator class",
						resolved_opclass_name)));

	return type;
}

int
ivfflat_type_dimensions(const IvfflatType *type, int32 typmod,
						 const char *column_name)
{
	if (typmod < 1)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("column \"%s\" does not have dimensions",
						column_name)));
	if (OidIsValid(type->support_procs[3]) && typmod == 1)
		ereport(ERROR,
				(errcode(ERRCODE_INVALID_PARAMETER_VALUE),
				 errmsg("dimensions must be greater than one for operator class \"%s\"",
						type->spec->opclass_name)));
	if (typmod > type->spec->max_dimensions)
		ereport(ERROR,
				(errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED),
				 errmsg("column cannot have more than %d dimensions for ivfflat index",
						type->spec->max_dimensions)));
	return typmod;
}

bool
ivfflat_type_accepts(const IvfflatType *type, Oid attribute_type, int32 typmod)
{
	return type != NULL &&
		attribute_type == type->input_type &&
		typmod >= 1 &&
		typmod <= type->spec->max_dimensions &&
		(!OidIsValid(type->support_procs[3]) || typmod > 1);
}

static Size
datum_size(const IvfflatType *type, int dimensions)
{
	if (type->spec->storage_kind == IVFFLAT_STORAGE_BIT)
		return VARBITTOTALLEN(dimensions);

	return PGVECTOR_HYPO_DATUM_HEADER_SIZE +
		type->spec->component_size * dimensions;
}

static Size
index_datum_size(Size full_size)
{
	Size		short_size =
		full_size - VARHDRSZ + VARHDRSZ_SHORT;

	/*
	 * All supported input types are packable varlena types.  index_form_tuple
	 * replaces a four-byte varlena header with a one-byte header when the
	 * complete packed datum fits in VARATT_SHORT_MAX.
	 */
	if (short_size <= VARATT_SHORT_MAX)
		return short_size;
	return full_size;
}

IvfflatPageLayout
ivfflat_type_page_layout(const IvfflatType *type, int dimensions)
{
	IvfflatPageLayout layout;
	Size		item_datum_size = datum_size(type, dimensions);
	Size		tuple_datum_size = index_datum_size(item_datum_size);

	/* PageAddItem aligns each complete list or index tuple independently. */
	layout.list_item_size =
		MAXALIGN(PGVECTOR_HYPO_IVFFLAT_LIST_HEADER_SIZE + item_datum_size) +
		sizeof(ItemIdData);
	layout.tuple_item_size =
		MAXALIGN(IndexInfoFindDataOffset(0) + tuple_datum_size) +
		sizeof(ItemIdData);
	return layout;
}

bool
ivfflat_type_is_valid(const IvfflatType *type)
{
	HeapTuple	opclass_tuple;
	Form_pg_opclass opclass_form;
	Oid			extension;
	Oid			extension_schema;
	Oid			expected_type;
	bool		valid;

	if (type == NULL || type->spec == NULL)
		return false;

	extension = get_extension_oid("vector", true);
	if (extension != type->extension)
		return false;
	extension_schema = get_extension_schema(extension);
	if (extension_schema != type->extension_schema)
		return false;

	if (type->spec->storage_kind == IVFFLAT_STORAGE_BIT)
		expected_type = BITOID;
	else
		expected_type = pgvector_type_oid(
			extension, extension_schema, type->spec->type_name);
	if (expected_type != type->input_type)
		return false;

	opclass_tuple = SearchSysCache1(
		CLAOID, ObjectIdGetDatum(type->opclass));
	if (!HeapTupleIsValid(opclass_tuple))
		return false;
	opclass_form = (Form_pg_opclass) GETSTRUCT(opclass_tuple);
	valid =
		opclass_form->opcmethod == type->access_method &&
		opclass_form->opcnamespace == type->extension_schema &&
		opclass_form->opcfamily == type->opfamily &&
		opclass_form->opcintype == type->input_type &&
		!OidIsValid(opclass_form->opckeytype) &&
		strcmp(NameStr(opclass_form->opcname),
			   type->spec->opclass_name) == 0;
	ReleaseSysCache(opclass_tuple);

	if (!valid ||
		getExtensionOfObject(AccessMethodRelationId, type->access_method) !=
		type->extension ||
		getExtensionOfObject(OperatorClassRelationId, type->opclass) !=
		type->extension ||
		getExtensionOfObject(OperatorFamilyRelationId, type->opfamily) !=
		type->extension)
		return false;

	return support_procs_match(type, true);
}

static double
clamp_fraction(double fraction)
{
	if (isnan(fraction) || fraction <= 0.0)
		return 0.0;
	if (fraction >= 1.0)
		return 1.0;
	return fraction;
}

typedef struct IvfflatMcvEstimate
{
	double		norm_excluded_fraction;
	double		largest_indexable_frequency;
	bool		complete;
} IvfflatMcvEstimate;

static IvfflatMcvEstimate
estimate_mcv(const IvfflatType *type, HeapTuple stats_tuple)
{
	AttStatsSlot mcv_slot;
	FmgrInfo	norm_proc;
	MemoryContext norm_context = NULL;
	MemoryContext old_context;
	IvfflatMcvEstimate estimate = {
		0.0,
		0.0,
		false
	};
	bool		has_norm_proc = OidIsValid(type->support_procs[1]);
	int			i;

	if (!get_attstatsslot(&mcv_slot, stats_tuple, STATISTIC_KIND_MCV,
						 InvalidOid,
						 ATTSTATSSLOT_VALUES | ATTSTATSSLOT_NUMBERS))
		return estimate;

	if (mcv_slot.valuetype != type->input_type)
	{
		free_attstatsslot(&mcv_slot);
		return estimate;
	}

	estimate.complete =
		mcv_slot.nvalues > 0 &&
		mcv_slot.nvalues == mcv_slot.nnumbers;
	if (has_norm_proc)
	{
		fmgr_info(type->support_procs[1], &norm_proc);
		norm_context = AllocSetContextCreate(
			CurrentMemoryContext, "pgvector_hypo norm statistics",
			ALLOCSET_SMALL_SIZES);
	}

	for (i = 0; i < Min(mcv_slot.nvalues, mcv_slot.nnumbers); i++)
	{
		double		frequency =
			clamp_fraction((double) mcv_slot.numbers[i]);
		bool		indexable = true;

		if (isnan((double) mcv_slot.numbers[i]) ||
			mcv_slot.numbers[i] < 0.0 ||
			mcv_slot.numbers[i] > 1.0)
			estimate.complete = false;

		if (has_norm_proc)
		{
			double		norm;

			old_context = MemoryContextSwitchTo(norm_context);
			norm = DatumGetFloat8(
				FunctionCall1Coll(
					&norm_proc, InvalidOid, mcv_slot.values[i]));
			MemoryContextSwitchTo(old_context);
			MemoryContextReset(norm_context);

			/* Match pgvector: only a positive norm is indexable. */
			indexable = norm > 0.0;
		}

		if (!indexable)
			estimate.norm_excluded_fraction += frequency;
		else if (frequency > estimate.largest_indexable_frequency)
			estimate.largest_indexable_frequency = frequency;
	}
	if (norm_context != NULL)
		MemoryContextDelete(norm_context);
	free_attstatsslot(&mcv_slot);

	estimate.norm_excluded_fraction =
		clamp_fraction(estimate.norm_excluded_fraction);
	return estimate;
}

IvfflatRowEstimate
ivfflat_type_estimate_rows(const IvfflatType *type, Relation relation,
						   AttrNumber attnum, double rows)
{
	HeapTuple	stats_tuple;
	IvfflatRowEstimate estimate = {
		Max(rows, 0.0),
		0.0
	};
	bool		inherited;

	/* Expression keys have no ordinary-column statistics at this seam. */
	if (type == NULL || attnum == InvalidAttrNumber)
		return estimate;

	inherited =
		relation->rd_rel->relkind == RELKIND_PARTITIONED_TABLE;
	stats_tuple = SearchSysCache3(
		STATRELATTINH,
		ObjectIdGetDatum(RelationGetRelid(relation)),
		Int16GetDatum(attnum),
		BoolGetDatum(inherited));
	if (HeapTupleIsValid(stats_tuple))
	{
		Form_pg_statistic stats =
			(Form_pg_statistic) GETSTRUCT(stats_tuple);
		IvfflatMcvEstimate mcv = estimate_mcv(type, stats_tuple);
		double		null_fraction = (double) stats->stanullfrac;
		bool		complete_null_fraction =
			!isnan(null_fraction) &&
			null_fraction >= 0.0 &&
			null_fraction <= 1.0;
		double		excluded_fraction =
			clamp_fraction(null_fraction);
		double		indexable_fraction;

		excluded_fraction += mcv.norm_excluded_fraction;
		indexable_fraction =
			1.0 - clamp_fraction(excluded_fraction);
		estimate.indexable_rows *= indexable_fraction;
		if (mcv.complete && complete_null_fraction &&
			indexable_fraction > 0.0)
			estimate.dominant_fraction = clamp_fraction(
				mcv.largest_indexable_frequency / indexable_fraction);
		ReleaseSysCache(stats_tuple);
	}

	return estimate;
}

Oid
ivfflat_type_opclass(const IvfflatType *type)
{
	return type->opclass;
}

Oid
ivfflat_type_opfamily(const IvfflatType *type)
{
	return type->opfamily;
}

Oid
ivfflat_type_input_type(const IvfflatType *type)
{
	return type->input_type;
}

Oid
ivfflat_type_access_method(const IvfflatType *type)
{
	return type->access_method;
}

const char *
ivfflat_type_name(const IvfflatType *type)
{
	return type->spec->type_name;
}

const char *
ivfflat_type_opclass_name(const IvfflatType *type)
{
	return type->spec->opclass_name;
}
