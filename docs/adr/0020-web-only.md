# ADR-0020: Local web application as the only distribution target

- Status: accepted
- Date: 2026-12-13
- Decider: maintainer
- Related: [PLAN.md](../../PLAN.md), [installed-app gate](../release.md#installed-app-gate)

The supported interface is the browser. The installed API serves the web build on
loopback, owns the workspace and supervises local workers. Development can use Vite.
Keep the offline browser workflows, including restart and replay, as the release gate.
This does not move research data or execution to a hosted service.

Remove native packaging from the roadmap instead of maintaining a second process
supervisor and release channel. This supersedes only the packaging assumptions in
ADRs 0001, 0006, 0008 and 0010. Their historical context, license policy, isolation
requirements and local access controls otherwise stand.
