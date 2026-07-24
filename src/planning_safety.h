#ifndef PGVECTOR_HYPO_PLANNING_SAFETY_H
#define PGVECTOR_HYPO_PLANNING_SAFETY_H

#include "postgres.h"

#include "nodes/plannodes.h"

typedef struct PlanningSafetySnapshot
{
	bool		is_plain_explain;
	int			planner_depth;
} PlanningSafetySnapshot;

PlanningSafetySnapshot planning_safety_enter_utility(PlannedStmt *statement);
void		planning_safety_leave_utility(PlanningSafetySnapshot snapshot);
void		planning_safety_enter_planner(void);
void		planning_safety_leave_planner(void);
bool		planning_safety_admits_candidate(bool extension_enabled);
bool		planning_safety_admits_name(bool extension_enabled);

#endif
