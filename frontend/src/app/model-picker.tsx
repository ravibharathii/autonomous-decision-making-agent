"use client";

import { useEffect, useState } from "react";

import { listModels, type ModelList } from "@/lib/api";

const RUNS_ON_NOTE: Record<ModelList["runs_on"], string | null> = {
  bedrock: null,
  fake: "fake mode: the fake agents run; your choice is recorded with the plan",
  ollama: "local mode: your Ollama model runs; your choice is recorded with the plan"
};

// The model selected before the learner picks one: the catalog default, or the first listed.
export function defaultModelId(list: ModelList): string {
  return (list.models.find((model) => model.default) ?? list.models[0]).model_id;
}

function cost(usd: number | null): string {
  return usd === null ? "price unknown" : `≈ $${usd.toFixed(4)} per plan`;
}

// The model dropdown (Slice 5c): the server's order, most expensive estimated plan first.
export function ModelPicker({
  value,
  onChange,
  onLoaded,
  disabled
}: {
  value: string;
  onChange: (modelId: string) => void;
  onLoaded: (models: ModelList) => void;
  disabled: boolean;
}) {
  const [list, setList] = useState<ModelList | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        // onLoaded, not onChange: the page applies the default only while nothing is chosen, so a
        // second load (React development mode runs effects twice) never undoes a choice.
        const loaded = await listModels();
        setList(loaded);
        onLoaded(loaded);
      } catch {
        setFailed(true);
      }
    }
    void load();
    // Load once; the callbacks are the page's state setters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (failed) {
    return <p className="note">Models could not be loaded; the default model will be used.</p>;
  }
  if (!list) {
    return null;
  }
  const note = RUNS_ON_NOTE[list.runs_on];
  return (
    <>
      <label>
        Model
        <select value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
          {list.models.map((model) => (
            <option key={model.model_id} value={model.model_id}>
              {[
                model.label,
                model.provider,
                model.open_weights ? "open weights" : null,
                cost(model.estimated_plan_cost_usd)
              ]
                .filter(Boolean)
                .join(" · ")}
            </option>
          ))}
        </select>
      </label>
      <p className="note">
        {`most expensive first · ${
          list.prices_as_of ? `prices from AWS as of ${list.prices_as_of}` : "prices unavailable"
        }${note ? ` · ${note}` : ""}`}
      </p>
    </>
  );
}

// The plan's model and what the plan actually cost (tokens × the model's prices).
export function ModelLine({
  modelId,
  costUsd,
  models
}: {
  modelId: string | null | undefined;
  costUsd: number | null | undefined;
  models: ModelList | null;
}) {
  if (!modelId) {
    return null;
  }
  const model = models?.models.find((entry) => entry.model_id === modelId);
  const name = model ? `${model.label}${model.open_weights ? " (open weights)" : ""}` : modelId;
  const spent = costUsd === null || costUsd === undefined ? "" : ` · $${costUsd.toFixed(4)}`;
  return <p className="model">Model: {name + spent}</p>;
}
