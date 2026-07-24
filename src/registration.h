#ifndef PGVECTOR_HYPO_REGISTRATION_H
#define PGVECTOR_HYPO_REGISTRATION_H

#include "postgres.h"

#include "nodes/pathnodes.h"
#include "utils/relcache.h"

#include "ivfflat_model.h"

typedef struct RegistrationResult
{
	Oid			indexoid;
	const char *indexname;
} RegistrationResult;

void		registration_initialize(void);
RegistrationResult registration_from_sql(const char *sql);
IvfflatModel *registration_find(Oid indexoid);
bool		registration_drop(Oid indexoid);
void		registration_reset(void);
bool		registration_add_relation_indexes(Relation relation,
											 RelOptInfo *rel,
											 Oid relid);
List	   *registration_all(void);

#endif
