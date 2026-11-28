"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  AdminApiError,
  listIngestions,
  listSources,
  searchMaterial,
  startIngestion,
  uploadSource,
  type Chunk,
  type IngestionJob,
  type Source
} from "@/lib/adminApi";
import { listSubjects, type Subject } from "@/lib/api";

const RESULT_LIMIT = 5;

function message(error: unknown): string {
  return error instanceof AdminApiError ? error.message : "The request failed. Is the API running?";
}

// Accept the line as printed by `grep ADMIN_TOKEN .env.admin`, and stray spaces from copying.
function cleanToken(value: string): string {
  return value.trim().replace(/^ADMIN_TOKEN=/, "").trim();
}

function statistics(job: IngestionJob): string {
  const value = (name: string) => job.statistics[name] ?? 0;
  return `${value("documents_scanned")} scanned · ${value("documents_indexed")} indexed · ${value(
    "documents_failed"
  )} failed`;
}

export default function AdminPage() {
  // The token lives only in this component's memory: never in browser storage (AC-03).
  const [tokenInput, setTokenInput] = useState("");
  const [token, setToken] = useState("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [sources, setSources] = useState<Source[]>([]);
  const [jobs, setJobs] = useState<IngestionJob[]>([]);
  const [title, setTitle] = useState("");
  const [officialUrl, setOfficialUrl] = useState("");
  const [version, setVersion] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Chunk[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    listSubjects()
      .then((configured) => {
        setSubjects(configured);
        setSubjectId(configured[0]?.subject_id ?? "");
      })
      .catch(() => setError("Subjects could not be loaded. Refresh the page to try again."));
  }, []);

  const load = useCallback(async (adminToken: string, subject: string) => {
    const [loadedSources, loadedJobs] = await Promise.all([
      listSources(adminToken, subject),
      listIngestions(adminToken)
    ]);
    setSources(loadedSources);
    setJobs(loadedJobs);
  }, []);

  async function handleUnlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const candidate = cleanToken(tokenInput);
    try {
      await load(candidate, subjectId);
      setToken(candidate);
    } catch (caught) {
      setError(
        caught instanceof AdminApiError && caught.status === 401
          ? "The admin token was not accepted."
          : message(caught)
      );
    }
  }

  function handleLock() {
    setToken("");
    setTokenInput("");
    setSources([]);
    setJobs([]);
    setResults(null);
    setNotice("");
  }

  async function handleSubjectChange(nextSubjectId: string) {
    setSubjectId(nextSubjectId);
    setResults(null);
    if (token) {
      await run(() => load(token, nextSubjectId));
    }
  }

  async function run(action: () => Promise<void>) {
    setError("");
    setNotice("");
    try {
      await action();
    } catch (caught) {
      setError(message(caught));
    }
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      return;
    }
    await run(async () => {
      const registered = await uploadSource(token, subjectId, {
        title,
        officialUrl,
        version,
        file
      });
      setNotice(
        `Registered version ${registered.version} of ${registered.title}. ` +
          "Start an ingestion to index it."
      );
      setSources(await listSources(token, subjectId));
    });
  }

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      setResults(await searchMaterial(token, subjectId, query, RESULT_LIMIT));
    });
  }

  return (
    <main>
      <header className="hero">
        <p className="eyebrow">Slice 3b · Administrator</p>
        <h1>Course material</h1>
        <p className="lede">Upload approved sources, index them, and test what search returns.</p>
      </header>

      <div className="workspace">
        <section className="panel" aria-labelledby="access-title">
          <h2 id="access-title">Access</h2>
          {token ? (
            <button type="button" onClick={handleLock}>
              Lock
            </button>
          ) : (
            <form onSubmit={handleUnlock}>
              <label>
                Admin token
                <input
                  type="password"
                  autoComplete="off"
                  value={tokenInput}
                  onChange={(event) => setTokenInput(event.target.value)}
                  required
                />
              </label>
              <button type="submit">Unlock</button>
            </form>
          )}

          <label>
            Subject
            <select
              value={subjectId}
              onChange={(event) => void handleSubjectChange(event.target.value)}
            >
              {subjects.map((subject) => (
                <option key={subject.subject_id} value={subject.subject_id}>
                  {subject.display_name}
                </option>
              ))}
            </select>
          </label>
          {error ? (
            <p role="alert" className="error">
              {error}
            </p>
          ) : null}
          {notice ? (
            <p role="status" className="notice">
              {notice}
            </p>
          ) : null}

          {token ? (
            <form onSubmit={handleUpload} aria-labelledby="upload-title">
              <h2 id="upload-title">Upload a source</h2>
              <label>
                Title
                <input value={title} onChange={(event) => setTitle(event.target.value)} required />
              </label>
              <label>
                Official URL
                <input
                  type="url"
                  value={officialUrl}
                  onChange={(event) => setOfficialUrl(event.target.value)}
                  required
                />
              </label>
              <label>
                Version
                <input
                  value={version}
                  onChange={(event) => setVersion(event.target.value)}
                  required
                />
              </label>
              <label>
                Document
                <input
                  type="file"
                  accept=".md,.txt,.pdf"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </label>
              <button type="submit">Upload</button>
            </form>
          ) : null}
        </section>

        {token ? (
          <section className="panel" aria-labelledby="sources-title">
            <h2 id="sources-title">Sources</h2>
            <table aria-labelledby="sources-title">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Version</th>
                  <th>State</th>
                </tr>
              </thead>
              <tbody>
                {sources.map((source) => (
                  <tr key={`${source.source_id}-${source.version}`}>
                    <td>
                      <a href={source.official_url} target="_blank" rel="noopener noreferrer">
                        {source.title}
                      </a>
                    </td>
                    <td>{source.version}</td>
                    <td>{source.current ? "Current" : "Previous"}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <h2>Ingestion</h2>
            <div className="field-row">
              <button
                type="button"
                onClick={() =>
                  void run(async () => {
                    await startIngestion(token);
                    setJobs(await listIngestions(token));
                  })
                }
              >
                Start ingestion
              </button>
              <button
                type="button"
                onClick={() => void run(async () => setJobs(await listIngestions(token)))}
              >
                Refresh status
              </button>
            </div>
            <ul className="jobs">
              {jobs.map((job) => (
                <li key={job.job_id}>
                  <div className="job-heading">
                    <strong className={job.status === "FAILED" ? "job-status failed" : "job-status"}>
                      {job.status}
                    </strong>
                    <time className="job-time" dateTime={job.started_at}>
                      {new Date(job.started_at).toLocaleString()}
                    </time>
                  </div>
                  <p>{statistics(job)}</p>
                  {job.failure_reasons.map((reason) => (
                    <p key={reason} className="error">
                      {reason}
                    </p>
                  ))}
                </li>
              ))}
            </ul>

            <h2>Test search</h2>
            <form onSubmit={handleSearch}>
              <label>
                Query
                <input value={query} onChange={(event) => setQuery(event.target.value)} required />
              </label>
              <button type="submit">Search</button>
            </form>
            {results && results.length === 0 ? (
              <p>No matching material. Has an ingestion completed?</p>
            ) : null}
            {results && results.length > 0 ? (
              <ol aria-label="Search results" className="results">
                {results.map((chunk) => (
                  <li key={chunk.chunk_id}>
                    <a href={chunk.official_url} target="_blank" rel="noopener noreferrer">
                      {chunk.title} ({chunk.version})
                    </a>{" "}
                    <em>score {chunk.score.toFixed(2)}</em>
                    <p>{chunk.text}</p>
                  </li>
                ))}
              </ol>
            ) : null}
          </section>
        ) : null}
      </div>
    </main>
  );
}
