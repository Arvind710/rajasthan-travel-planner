import { applyPatch, type Operation } from "fast-json-patch";
import type { PlanDocument } from "@/lib/types/plan";

export interface PlanPatchOp {
  op: string;
  path: string;
  value?: unknown;
  from?: string;
  [k: string]: unknown;
}

export interface PatchResult {
  ok: boolean;
  doc: PlanDocument | null;
}

/**
 * Applies one plan_delta's json_patch array atomically: either every op
 * succeeds and the whole (new, cloned) document is returned, or nothing is
 * mutated and `ok: false` is returned — the tree must never be left
 * partially patched (EV-P6-02).
 *
 * `path: "/"` is the backend's non-strict-RFC6901 convention for "replace
 * the whole document root" (see backend/app/orchestrator/revise.py's
 * `compute_json_diff`, which emits `path or "/"` at the root) — strict
 * RFC6901 would read "/" as the property named "", so it's special-cased
 * here rather than handed to the JSON Patch library.
 */
export function tryApplyPlanPatch(plan: PlanDocument | null, ops: PlanPatchOp[]): PatchResult {
  let doc: unknown = plan ?? {};
  try {
    for (const op of ops) {
      if (op.path === "/") {
        doc = op.value;
        continue;
      }
      const result = applyPatch(doc as Record<string, unknown>, [op as Operation], true, false);
      doc = result.newDocument;
    }
    return { ok: true, doc: doc as PlanDocument };
  } catch {
    return { ok: false, doc: null };
  }
}
