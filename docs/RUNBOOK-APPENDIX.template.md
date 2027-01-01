# Runbook Appendix — [POC Name]

This appendix contains POC-specific details for the `[POC Name]` proof of concept. It supplements the generic operator runbook at `docs/RUNBOOK.md`.

---

## POC Identity

| Field | Value |
|-------|-------|
| Domain name | `[from config/domain.yaml: name]` |
| Langfuse project | `[from config/domain.yaml: langfuse_project_name]` |
| Dataset name | `[from config/domain.yaml: dataset_name]` |
| Prompt name | `[from config/domain.yaml: prompt_name]` |

---

## Langfuse URLs

| Resource | URL |
|----------|-----|
| Langfuse project | `[e.g. http://localhost:3000/project/<project-id>]` |
| Traces | `[project URL]/traces` |
| Experiments | `[project URL]/experiments` |
| Annotation queues | `[project URL]/annotation-queues` |

---

## Dashboards

| Dashboard | ID | URL |
|-----------|----|-----|
| [overview_dashboard value] | `[dashboard-id]` | `[project URL]/dashboards/[id]` |
| POC - Client overview | `[dashboard-id]` | `[project URL]/dashboards/[id]` |
| POC - Engineering | `[dashboard-id]` | `[project URL]/dashboards/[id]` |
| POC - Sign-off | `[dashboard-id]` | `[project URL]/dashboards/[id]` |

---

## Dataset Composition

### Holdout split

| Metric | Count |
|--------|------:|
| Total cases | `[n]` |
| By decision | approve: `[n]`, review: `[n]`, reject: `[n]` |

### Development split

| Metric | Count |
|--------|------:|
| Total cases | `[n]` |
| By decision | approve: `[n]`, review: `[n]`, reject: `[n]` |

### Edge tags

| Tag | Holdout | Dev |
|-----|--------:|----:|
| `[tag1]` | `[n]` | `[n]` |
| `[tag2]` | `[n]` | `[n]` |

---

## Metrics and Gates

### Proportion metrics (from config/domain.yaml)

| Metric name | Expected field | Predicted field | Match type |
|-------------|----------------|-----------------|------------|
| `[metric1]` | `[field]` | `[field]` | exact/set/recall |
| `[metric2]` | `[field]` | `[field]` | exact/set/recall |

### Acceptance criteria (from config/acceptance.yaml)

| Criterion ID | Metric | Threshold | minimum_n | Hard gate |
|--------------|--------|----------:|----------:|-----------|
| `[id1]` | `[metric]` | `[value]` | `[n]` | yes/no |
| `[id2]` | `[metric]` | `[value]` | `[n]` | yes/no |

### Samples needed scores

The eval publish writes `samples_needed_<metric>` scores for each acceptance criterion. These indicate how many additional cases are required to reach a decisive verdict:

| Score value | Meaning |
|-------------|---------|
| `0` | Verdict is already decisive |
| positive | Extra cases needed |
| `-1` | Unreachable at current rate |

For each configured metric (`[metric1]`, `[metric2]`, etc.), publish writes:
- `samples_needed_[metric]` — overall samples needed
- `samples_needed_[tag]_[metric]` — per-subset samples needed (for each edge tag)

Use the Sign-off and Engineering dashboards to view these scores. They help plan data collection when verdicts are inconclusive.

---

## Observation Names

| Role | Name |
|------|------|
| Root observation | `[from config/domain.yaml: root_observation]` |
| Generation observation | `[from config/domain.yaml: generation_observation]` |

---

## Human Review Configuration

| Setting | Value |
|---------|-------|
| Review queue | `[from config/domain.yaml: review_queue]` |
| Weekly queue | `[from config/domain.yaml: weekly_queue]` |
| Decision score | `[from config/domain.yaml: human_decision_score]` |
| Task score | `[from config/domain.yaml: human_task_score]` |
| Note quality score | `[from config/domain.yaml: human_note_score]` |

---

## Custom Steps for This POC

### [Step title]

**Purpose:** [Why this step exists for this POC]

**Steps:**

1. [Step 1]
2. [Step 2]

**What good looks like:**

[Description]

---

## Known Limitations

- [Limitation 1]
- [Limitation 2]

---

## Contacts

| Role | Name | Contact |
|------|------|---------|
| Problem owner | [Name] | [Email/Slack] |
| Technical lead | [Name] | [Email/Slack] |
