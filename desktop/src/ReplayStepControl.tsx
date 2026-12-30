export function ReplayStepControl({
  id,
  step,
  stepCount,
  disabled,
  onRequest,
}: {
  id: string;
  step: number;
  stepCount: number;
  disabled: boolean;
  onRequest: (step: number) => void;
}) {
  return (
    <div className="replay-step-control">
      <label htmlFor={id}>
        Showing modeled step{" "}
        <span>
          {step} / {stepCount}
        </span>
      </label>
      <input
        id={id}
        type="range"
        min={0}
        max={stepCount}
        value={step}
        aria-valuetext={`Showing checked step ${step} of ${stepCount}`}
        onChange={(event) => onRequest(Number(event.target.value))}
        disabled={disabled || stepCount === 0}
      />
    </div>
  );
}
