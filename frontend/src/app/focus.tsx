import type { Plan } from "@/lib/api";
import { topicLabel } from "@/lib/labels";

// A topic's title as the plan version stored it (Slice 5d); older plans derive it from the ID.
export function topicTitle(plan: Plan, topicId: string): string {
  return plan.topics?.find((topic) => topic.topic_id === topicId)?.title ?? topicLabel(topicId);
}

// The curated topic the goal picked, why, and how much of the subject the path covers.
export function FocusLine({ plan, subjectName }: { plan: Plan; subjectName: string }) {
  const focus = plan.focus;
  if (!focus) {
    return null;
  }
  const size = plan.subject_topic_count
    ? `${plan.activities.length} of ${plan.subject_topic_count} topics in ${subjectName}`
    : null;
  if (focus.source === "fallback") {
    return (
      <div className="focus fallback">
        <p>Focus could not be picked; showing the whole subject</p>
        {size ? <p className="note">{size}</p> : null}
      </div>
    );
  }
  return (
    <div className="focus">
      <p>
        <strong>{`Focus: ${focus.title}`}</strong>
      </p>
      <p className="note">{focus.reason}</p>
      {size ? <p className="note">{size}</p> : null}
    </div>
  );
}
