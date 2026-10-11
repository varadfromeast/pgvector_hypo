#ifndef PGVECTOR_HYPO_REGISTRATION_H
#define PGVECTOR_HYPO_REGISTRATION_H

#include "postgres.h"

#include "nodes/pathnodes.h"
#include "utils/relcache.h"

typedef struct RegistrationResult
{
	Oid			indexoid;
	const char *indexname;
} RegistrationResult;

typedef struct RegistrationInfo
{
	Oid			indexoid;
	Oid			relid;
	AttrNumber	attnum;
	int32		lists;
	int			dimensions;
	BlockNumber pages;
	const char *name;
} RegistrationInfo;

typedef void (*RegistrationVisitor) (const RegistrationInfo *info,
									 void *context);

void		registration_initialize(void);
RegistrationResult registration_from_sql(const char *sql);
const char *registration_name(Oid indexoid);
bool		registration_drop(Oid indexoid);
void		registration_reset(void);
void		registration_visit(RegistrationVisitor visitor, void *context);
bool		registration_add_relation_indexes(Relation relation,
										 PlannerInfo *root,
										 RelOptInfo *rel,
										 Oid relid);

#endif
