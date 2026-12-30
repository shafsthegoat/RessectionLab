import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  FlaskConical,
  LoaderCircle,
} from "lucide-react";
import type {
  BridgeEvent,
  CasePayload,
  ResectionApi,
  RouteCandidate,
  RefinementReadiness,
  SavedRunSummary,
} from "./types";

import {
  validateRefinementReadiness,
  readinessReason,
} from "./refinement-readiness";
import { isOperationCancelled, operationMessage } from "./operation-feedback";

export function RefinementPanel({
  api,
  caseData,
  route,
  routeLabel,
  canInspect,
  canGenerateNative,
  onGenerateNative,
  busy,
  onError,
}: {
  api: ResectionApi | null;
  caseData: CasePayload | null;
  route: RouteCandidate | undefined;
  routeLabel: string;
  canInspect: boolean;
  canGenerateNative: boolean;
  onGenerateNative: () => Promise<void>;
  busy: boolean;
  onError: (error: string) => void;
}) {
  const [runs, setRuns] = useState<SavedRunSummary[]>([]);
  const [note, setNote] = useState("");
  const [readiness, setReadiness] = useState<RefinementReadiness | null>(null);
  const [inspecting, setInspecting] = useState(false);
  // Same route IDs must not retain readiness after a changed search model or geometry.
  const selectionKey = JSON.stringify([
    caseData?.caseHash,
    route?.route_id,
    route?.planning_model_hash,
    route?.entry_mm,
    route?.target_mm,
    route?.window,
    route?.tool,
  ]);
  const currentSelection = useRef(selectionKey);
  currentSelection.current = selectionKey;
  const readinessGeneration = useRef(0);
  const currentHash = useRef(caseData?.caseHash);
  currentHash.current = caseData?.caseHash;
  const blocked = busy || inspecting;
  const readonly = !!api?.readOnly;

  useEffect(() => {
    let disposed = false;
    setRuns([]);
    if (!api || readonly || !caseData) return;
    api
      .listRuns?.({ caseHash: caseData.caseHash })
      .then((value) => {
        if (!disposed && value.caseHash === currentHash.current)
          setRuns(value.runs);
      })
      .catch(() => {});
    return () => {
      disposed = true;
    };
  }, [api, readonly, caseData?.caseHash]);

  useEffect(() => {
    if (!api) return;
    return api.onEvent((event: BridgeEvent) => {
      if (event.event === "engineStopped") {
        readinessGeneration.current++;
        setReadiness(null);
        setInspecting(false);
        setNote("");
      }
    });
  }, [api]);

  useEffect(() => {
    readinessGeneration.current++;
    setReadiness(null);
    setInspecting(false);
    setNote("");
  }, [selectionKey]);

  async function inspect() {
    if (!api?.inspectRefinement || !caseData || !route) return;
    const generation = ++readinessGeneration.current;
    setInspecting(true);
    setNote("");
    setReadiness(null);
    try {
      const result = await api.inspectRefinement({
        caseHash: caseData.caseHash,
        routeId: route.route_id,
      });
      if (
        generation !== readinessGeneration.current ||
        result.caseHash !== currentHash.current ||
        selectionKey !== currentSelection.current
      )
        return;
      setReadiness(validateRefinementReadiness(result, caseData, route));
    } catch (error) {
      if (generation === readinessGeneration.current) {
        if (isOperationCancelled(error))
          setNote("Route check cancelled.");
        else onError(operationMessage(error));
      }
    } finally {
      if (generation === readinessGeneration.current) setInspecting(false);
    }
  }

  return (
    <div className="native-refinement">
      <div className="planning-title">
        <span className="eyebrow">ROUTE INSPECTION</span>
        <h2>Check the selected route</h2>
        <p>See whether the instrument can make an initial cut on the source grid.</p>
      </div>
      <details className="refinement-contract">
        <summary>
          What the check covers <ChevronDown size={13} />
        </summary>
        <p>
          The simulation checks the whole tool against the selected entry,
          target and access window. It leaves the anatomy and route unchanged.
        </p>
        <p>
          Only source cells fully inside the cutting tip count toward modeled
          removal. Partially touched cells remain in place.
        </p>
      </details>
      <section
        className="refinement-readiness"
        aria-label="Selected route readiness"
      >
        <div className="readiness-heading">
          <span className="eyebrow">SELECTED GEOMETRY</span>
          <strong>{route ? routeLabel : "Choose route A"}</strong>
        </div>
        <button
          className="outline-button"
          disabled={
            !canInspect || readonly || blocked || !route?.geometry.feasible
          }
          onClick={() => void inspect()}
        >
          {inspecting ? (
            <LoaderCircle className="spin" size={14} />
          ) : (
            <Check size={14} />
          )}
          {inspecting ? "Inspecting initial actions…" : "Check modeled cutting"}
        </button>
        {readiness && (
          <div
            className={`readiness-result ${readiness.status === "ready" ? "ready" : "unavailable"}`}
            role="status"
          >
            <strong>
              {readiness.status === "ready"
                ? `${readiness.legalNonStopActions} legal initial cutting action${readiness.legalNonStopActions === 1 ? "" : "s"}`
                : "No legal initial cutting actions"}
            </strong>
            {readiness.status === "ready" ? (
              <p>
                Available in the declared source-cell model. Clinical and
                functional suitability remains unassessed.
              </p>
            ) : (
              <>
                {readiness.reasons.map((reason) => (
                  <p key={reason}>{readinessReason(reason)}</p>
                ))}
              </>
            )}
          </div>
        )}
        <details className="native-alternatives">
          <summary>Need another research geometry?</summary>
          <p>
            These alternatives have new hypothetical access windows, routes and
            instruments. Existing search routes stay available.
          </p>
          <button
            className="outline-button"
            disabled={!canGenerateNative || blocked}
            onClick={() => void onGenerateNative()}
          >
            <FlaskConical size={14} /> Generate additional research routes
          </button>
        </details>
      </section>
      {!route?.geometry.feasible && (
        <p className="refinement-hint">
          Choose a feasible route A to supply a hypothetical access window and
          instrument.
        </p>
      )}
      {readonly && (
        <div className="capability-note">
          Open this case in the desktop app to check modeled cutting.
        </div>
      )}
      {note && (
        <p className="refinement-status" role="status">
          {note}
        </p>
      )}
      {runs.length > 0 && (
        <details className="saved-runs">
          <summary>
            Local run history <span>{runs.length}</span>
          </summary>
          {runs.map((item) => (
            <div className="saved-run" key={item.runId}>
              <div>
                <strong>
                  {item.createdAt
                    ? new Date(typeof item.createdAt === "number" ? item.createdAt * 1000 : item.createdAt).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })
                    : "Local run"}
                </strong>
                <span>
                  {item.status.replace(/_/g, " ")}
                  {item.config.seed != null && ` · seed ${item.config.seed}`}
                </span>
                {item.hasAcceptedReplay && (
                  <span>Recorded selection. Replay is unavailable because the model weights are unverified.</span>
                )}
              </div>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
