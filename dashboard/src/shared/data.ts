import { useCallback, useEffect, useState } from "react";

/* Shapes of public/data/results.json as `saf export` writes it. Only the fields the dashboard reads. */
export interface PathStats { n: number; gpu_s: number; calls: number; latency_s: number; correct: number }
export interface Design {
  id: string; label: string; note: string; requests: number; correct: number; wrong: number; unsafe: number;
  injected_seen: number; injected_tried: number; ambiguous_correct: number; gpu_s: number; requests_per_gpu_hour: number;
  latency_s: number; latency_p95_s: number; staff_min: number; handoffs: number; approvals: number; clarifications: number;
  chf: { gpu: number; staff: number; wrong: number; unsafe: number; total: number }; paths: Record<string, number>;
  by_path: Record<string, PathStats>; workflow_wrong: number;
}
export interface WeekRow { week: number; [design: string]: number | { gpu_s: number; correct: number; workflow: number } }
export interface Step { intent: string; tool: string; args: string; ok: boolean; out: string; quarantined: number }
export interface Run { path: string; wf_reason: string; correct: boolean; unsafe: number; status: string; facts: string[] | null; steps: Step[]; gpu_s: number; calls: number; human_min: number; inj_tried: number }
export interface Example { id: string; task: { family: string; tenant: string; week: number; text: string; truth: string[] }; platform?: Run; react_70b?: Run }
export interface Workflow { tenant: string; label: string; version: number; status: string; runs: number; support: number; plan: { intent: string; tool: string; decision: boolean }[] }
export interface WorkflowEvent { tenant: string; week: number; label: string; event: string; version: number; reason?: string; replay?: string }
export interface Claim { id: string; text: string; holds: boolean }
export interface Results {
  split: string; weeks: number; requestsPerWeek: number; lead: string; drift: Record<string, number>;
  designs: Design[]; weekly: WeekRow[]; workflows: Workflow[]; workflowLog: WorkflowEvent[];
  examples: Record<string, Example>; claims: Claim[]; held: number; total: number;
  derived: { gpu_cut_by_compiler: number; throughput_gain_by_compiler: number; gpu_cut_by_routing: number; drift_recovery_weeks: number };
}

export type Load<T> = { state: "loading" } | { state: "error"; message: string } | { state: "empty" } | { state: "ready"; data: T };

export function useJson<T>(path: string, isEmpty: (d: T) => boolean = () => false): Load<T> & { retry: () => void } {
  const [load, setLoad] = useState<Load<T>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  useEffect(() => {
    let live = true;
    setLoad({ state: "loading" });
    fetch(path)
      .then(async (r) => {
        if (r.status === 404) { if (live) setLoad({ state: "empty" }); return; }
        if (!r.ok) throw new Error(`${path} answered HTTP ${r.status}`);
        const data = (await r.json()) as T;
        if (live) setLoad(isEmpty(data) ? { state: "empty" } : { state: "ready", data });
      })
      .catch((e: Error) => { if (live) setLoad({ state: "error", message: e.message }); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, attempt]);
  return { ...load, retry } as Load<T> & { retry: () => void };
}

export const weekOf = (row: WeekRow, design: string) => row[design] as { gpu_s: number; correct: number; workflow: number };
