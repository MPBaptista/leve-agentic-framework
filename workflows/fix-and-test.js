/**
 * Example Workflow: Fix and Test
 * 
 * This workflow automates the cycle of:
 * 1. Identifying a bug or task.
 * 2. Calling the test-engineer skill to find the issue.
 * 3. Applying a fix.
 * 4. Verifying the fix.
 * 
 * Note: This is a structural example of how you would define a workflow 
 * in Pi to orchestrate multiple subagents.
 */

async function fixAndTest(task) {
    // 1. Use test-engineer to find the failure
    const diagnosis = await subagent({
        agent: "worker",
        task: `Use the test-engineer skill to diagnose the following issue: ${task}`
    });

    // 2. Apply the fix (simplified)
    const fix = await subagent({
        agent: "worker",
        task: `Based on this diagnosis: ${diagnosis}, apply a fix to the codebase.`
    });

    // 3. Verify the fix
    const verification = await subagent({
        agent: "worker",
        task: `Verify the fix with the test-engineer skill: ${fix}`
    });

    return { diagnosis, fix, verification };
}
