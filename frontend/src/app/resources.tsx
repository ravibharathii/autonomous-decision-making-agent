"use client";

import { useState } from "react";

import { findResources, type ResourcePick, type TopicResources } from "@/lib/api";

const KIND_LABELS: Record<ResourcePick["kind"], string> = {
  video: "Video",
  book: "Book",
  article: "Article",
  course: "Course"
};
const MISSING_WORDS: Record<string, string> = { video: "videos", book: "books", article: "articles" };

// The API builds every URL, but only web links are ever rendered as links.
function isWebLink(url: string): boolean {
  return /^https:\/\//i.test(url);
}

function missingNote(missing: string[]): string | null {
  if (missing.length === 0) {
    return null;
  }
  const words = missing.map((kind) => MISSING_WORDS[kind]);
  const named = words.length === 1 ? words[0] : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
  return `${named.charAt(0).toUpperCase()}${named.slice(1)} could not be searched right now.`;
}

function ResourceList({ topic, found }: { topic: string; found: TopicResources }) {
  const missing = missingNote(found.missing);
  return (
    <div className="resources">
      {found.picks.length > 0 ? (
        <ul aria-label={`Free resources for ${topic}`}>
          {found.picks.map((pick) => (
            <li key={pick.url}>
              <span className={`kind ${pick.kind}`}>{KIND_LABELS[pick.kind]}</span>{" "}
              {isWebLink(pick.url) ? (
                <a href={pick.url} target="_blank" rel="noopener noreferrer">
                  {pick.title}
                </a>
              ) : (
                <span>{pick.title}</span>
              )}
              <small>{` · ${pick.source}`}</small>
              <p className="note">{pick.reason}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="note">No free resources were found for this topic.</p>
      )}
      {found.source === "fallback" ? (
        <p className="note">Picked automatically: the top result of each kind.</p>
      ) : null}
      {missing ? <p className="note">{missing}</p> : null}
      {found.videos === "resting" ? <p className="note">Video search is resting until tomorrow.</p> : null}
    </div>
  );
}

// Slice 5f: free videos, books, articles and courses for one topic, found on request.
export function ResourcesPanel({
  planId,
  topicId,
  topic,
  resources,
  readOnly
}: {
  planId: string;
  topicId: string;
  topic: string;
  resources: TopicResources | null;
  readOnly: boolean;
}) {
  const [found, setFound] = useState<TopicResources | null>(resources);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (found) {
    return <ResourceList topic={topic} found={found} />;
  }
  if (readOnly) {
    return null;
  }

  async function find() {
    setLoading(true);
    setError("");
    try {
      setFound(await findResources(planId, topicId));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="resources">
      <button
        type="button"
        className="secondary"
        onClick={find}
        disabled={loading}
        aria-label={`Find free resources for ${topic}`}
      >
        {loading ? "Finding free resources…" : "Find free resources"}
      </button>
      {error ? <p role="alert" className="error">{error}</p> : null}
    </div>
  );
}
