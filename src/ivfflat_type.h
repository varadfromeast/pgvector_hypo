#ifndef PGVECTOR_HYPO_IVFFLAT_TYPE_H
#define PGVECTOR_HYPO_IVFFLAT_TYPE_H

#include "postgres.h"

typedef struct IvfflatType IvfflatType;

typedef struct IvfflatPageLayout
{
	Size		list_item_size;
	Size		tuple_item_size;
} IvfflatPageLayout;

const IvfflatType *ivfflat_type_resolve(Oid attribute_type, Oid opclass,
										Oid opclass_input_type);
int			ivfflat_type_dimensions(const IvfflatType *type, int32 typmod,
								 const char *column_name);
bool		ivfflat_type_accepts(const IvfflatType *type, Oid attribute_type,
								 int32 typmod);
IvfflatPageLayout ivfflat_type_page_layout(const IvfflatType *type,
											 int dimensions);

#endif
