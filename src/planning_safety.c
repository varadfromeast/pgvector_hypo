#include "postgres.h"

#include "commands/defrem.h"
#include "commands/explain.h"
#include "nodes/parsenodes.h"

#include "planning_safety.h"

static PlanningSafetySnapshot safety_state = {false, 0};

static bool
is_plain_explain(PlannedStmt *statement)
{
	Node	   *node;
	Node	   *query;
	ListCell   *cell;

	if (statement == NULL)
		return false;
	node = statement->utilityStmt;
	if (node == NULL || !IsA(node, ExplainStmt))
		return false;

	foreach(cell, ((ExplainStmt *) node)->options)
	{
		DefElem    *option = (DefElem *) lfirst(cell);

		if (strcmp(option->defname, "analyze") == 0 &&
			defGetBoolean(option))
			return false;
	}

	query = ((ExplainStmt *) node)->query;
	if (IsA(query, ExecuteStmt) ||
		(IsA(query, Query) &&
		 ((Query *) query)->utilityStmt != NULL &&
		 IsA(((Query *) query)->utilityStmt, ExecuteStmt)))
		return false;

	return true;
}

PlanningSafetySnapshot
planning_safety_enter_utility(PlannedStmt *statement)
{
	PlanningSafetySnapshot previous = safety_state;

	safety_state.is_plain_explain = is_plain_explain(statement);
	return previous;
}

void
planning_safety_leave_utility(PlanningSafetySnapshot snapshot)
{
	safety_state = snapshot;
}

void
planning_safety_enter_planner(void)
{
	safety_state.planner_depth++;
}

void
planning_safety_leave_planner(void)
{
	Assert(safety_state.planner_depth > 0);
	safety_state.planner_depth--;
}

bool
planning_safety_admits_candidate(bool extension_enabled)
{
	return extension_enabled &&
		safety_state.is_plain_explain &&
		safety_state.planner_depth == 1;
}

bool
planning_safety_admits_name(bool extension_enabled)
{
	return extension_enabled && safety_state.is_plain_explain;
}
