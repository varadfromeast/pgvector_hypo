#ifndef PGVECTOR_HYPO_IVFFLAT_MODEL_H
#define PGVECTOR_HYPO_IVFFLAT_MODEL_H

#include "postgres.h"

#include "nodes/pathnodes.h"
#include "utils/relcache.h"

#define PGVECTOR_HYPO_MAX_LISTS 32768

typedef struct IvfflatModel IvfflatModel;

IvfflatModel *ivfflat_model_create(Oid relid, const char *column_name,
								   int32 lists, const char *opclass_name);
void		ivfflat_model_assign_identity(IvfflatModel *model, Oid indexoid);
void		ivfflat_model_destroy(IvfflatModel *model);
bool		ivfflat_model_matches_relation(const IvfflatModel *model, Oid relid);
bool		ivfflat_model_can_model_relation(const IvfflatModel *model,
										   Relation relation,
										   Oid relid,
										   AttrNumber *attnum,
										   int *dimensions);
IndexOptInfo *ivfflat_model_make_index(Relation relation, RelOptInfo *rel,
									  IvfflatModel *model,
									  AttrNumber attnum,
									  int dimensions);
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
