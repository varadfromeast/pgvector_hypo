#ifndef PGVECTOR_HYPO_IVFFLAT_MODEL_H
#define PGVECTOR_HYPO_IVFFLAT_MODEL_H

#include "postgres.h"

#include "nodes/pathnodes.h"
#include "utils/relcache.h"

#define PGVECTOR_HYPO_MAX_LISTS 32768

typedef struct IvfflatModel IvfflatModel;

IvfflatModel *ivfflat_model_create(Oid relid, const char *column_name,
								   Node *expression, int32 lists,
								   List *opclass_name, Node *predicate);
void		ivfflat_model_assign_identity(IvfflatModel *model, Oid indexoid);
IndexOptInfo *ivfflat_model_derive_index(PlannerInfo *root,
									 Relation relation,
									 RelOptInfo *rel,
									 IvfflatModel *model,
									 Oid relid,
									 const List *ancestors);
void		ivfflat_model_costestimate(IvfflatModel *model, PlannerInfo *root,
								   IndexPath *path, double loop_count,
								   Cost *indexStartupCost,
								   Cost *indexTotalCost,
								   Selectivity *indexSelectivity,
								   double *indexCorrelation,
								   double *indexPages);

Oid			ivfflat_model_indexoid(const IvfflatModel *model);
Oid			ivfflat_model_relid(const IvfflatModel *model);
AttrNumber ivfflat_model_attnum(const IvfflatModel *model);
int32		ivfflat_model_lists(const IvfflatModel *model);
int			ivfflat_model_dimensions(const IvfflatModel *model);
BlockNumber ivfflat_model_pages(const IvfflatModel *model);
const char *ivfflat_model_name(const IvfflatModel *model);

#endif
