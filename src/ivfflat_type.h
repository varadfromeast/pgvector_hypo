#ifndef PGVECTOR_HYPO_IVFFLAT_TYPE_H
#define PGVECTOR_HYPO_IVFFLAT_TYPE_H

#include "postgres.h"

#include "nodes/pg_list.h"
#include "utils/relcache.h"

typedef struct IvfflatType IvfflatType;

typedef struct IvfflatPageLayout
{
	Size		list_item_size;
	Size		tuple_item_size;
} IvfflatPageLayout;

typedef struct IvfflatRowEstimate
{
	double		indexable_rows;
	/* Largest proven MCV share among indexable rows; zero means unknown. */
	double		dominant_fraction;
} IvfflatRowEstimate;

const IvfflatType *ivfflat_type_resolve(Oid attribute_type,
										Oid access_method,
										List *opclass_name);
int			ivfflat_type_dimensions(const IvfflatType *type, int32 typmod,
								 const char *column_name);
bool		ivfflat_type_accepts(const IvfflatType *type, Oid attribute_type,
								 int32 typmod);
IvfflatPageLayout ivfflat_type_page_layout(const IvfflatType *type,
											 int dimensions);
bool		ivfflat_type_is_valid(const IvfflatType *type);
IvfflatRowEstimate ivfflat_type_estimate_rows(const IvfflatType *type,
											   Relation relation,
											   AttrNumber attnum,
											   double rows);
Oid			ivfflat_type_opclass(const IvfflatType *type);
Oid			ivfflat_type_opfamily(const IvfflatType *type);
Oid			ivfflat_type_input_type(const IvfflatType *type);
Oid			ivfflat_type_access_method(const IvfflatType *type);
const char *ivfflat_type_name(const IvfflatType *type);
const char *ivfflat_type_opclass_name(const IvfflatType *type);

#endif
