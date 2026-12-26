"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type SubmitEvent, useRef, useState } from "react";

import {
  type Attempt,
  call,
  type Case,
  type Report,
  useApi,
  useUser,
} from "../../api";
import {
  Call,
  condition,
  ErrorMessage,
  Loading,
  Mark,
  Page,
  Source,
  utc,
  words,
} from "../../ui";

const ENDED = ["resolved", "escalated", "no_fault_found"];

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const user = useUser();
  const { data, error, setData, reload } = useApi<Case>(user && `/cases/${id}`);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const state = useRef<HTMLParagraphElement>(null);
  const isEngineer = user?.role === "engineer";

  async function act(action: "investigate" | "approve", body: object) {
    setBusy(true);
    setRefused("");
    try {
      setData(await call<Case>(`/cases/${id}/${action}`, body));
    } catch (error) {
      setRefused((error as Error).message);
      // Somebody else may have changed the case.
      reload();
    }
    setBusy(false);
    // The button that was pressed is gone, and the keyboard needs a place to go on.
    state.current?.focus();
  }

  return (
    <Page user={user} title={`Case ${id}`}>
      <Loading data={data} error={error} />
      {data && (
        <>
          <p ref={state} tabIndex={-1} role="status" aria-label="State">
            <Mark of={data.state} />
          </p>
          <dl className="facts">
            <div>
              <dt>Sensor</dt>
              <dd>
                <Link href={`/sensors/${data.sensor_id}`}>{data.sensor_id}</Link>
              </dd>
            </div>
            <div>
              <dt>Description</dt>
              <dd className="untrusted">{data.description}</dd>
            </div>
            {data.attempt && (
              <div>
                <dt>Attempt</dt>
                <dd>
                  {condition(data.attempt)} <Source attempt={data.attempt} />
                </dd>
              </div>
            )}
          </dl>
          <ErrorMessage>{refused}</ErrorMessage>
          {data.attempt ? (
            <Played
              data={data}
              approve={
                isEngineer ? (proposal) => act("approve", { proposal }) : undefined
              }
              busy={busy}
            />
          ) : (
            <Attempts
              attempts={data.attempts}
              play={isEngineer ? (attempt) => act("investigate", { attempt }) : undefined}
              busy={busy}
            />
          )}
          {isEngineer && data.state === "investigating" && (
            <button disabled={busy} onClick={() => act("investigate", {})}>
              Play on
            </button>
          )}
          {data.attempt && ENDED.includes(data.state) && (
            <AgentReport caseId={data.id} attempt={data.attempt} />
          )}
        </>
      )}
    </Page>
  );
}

/** The list before playback. Without play, it is only for reading. */
function Attempts({
  attempts,
  play,
  busy,
}: {
  attempts: Attempt[];
  play?: (attempt: FormDataEntryValue | null) => void;
  busy: boolean;
}) {
  const first = attempts.find(
    (attempt) => attempt.round === 1 && attempt.condition === "without_runbook",
  );

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    play?.(new FormData(event.currentTarget).get("attempt"));
  }

  if (attempts.length === 0) return <p>There is no saved attempt for this sensor.</p>;
  return (
    <form onSubmit={submit}>
      <fieldset>
        <legend>Saved attempts</legend>
        {attempts.map((attempt) => (
          <div key={attempt.id}>
            <label className="choice">
              {play && (
                <input
                  type="radio"
                  name="attempt"
                  value={attempt.id}
                  defaultChecked={attempt === first}
                  required
                />
              )}
              {condition(attempt)}
            </label>{" "}
            <Source attempt={attempt} /> <code>{attempt.id}</code>
          </div>
        ))}
      </fieldset>
      {play && <button disabled={busy}>Play</button>}
    </form>
  );
}

/** The steps so far, with each proposal where the agent made it. */
function Played({
  data,
  approve,
  busy,
}: {
  data: Case;
  approve?: (proposal: number) => void;
  busy: boolean;
}) {
  const proposalsAfter = (count: number) =>
    data.proposals
      .filter((proposal) => proposal.after_step === count)
      .map((proposal) => (
        <tr key={`proposal-${proposal.number}`} className="proposal">
          <td>Proposal {proposal.number}</td>
          <td>
            <Call call={proposal} />
          </td>
          <td>
            <Mark of={proposal.approved ? "approved" : "waiting_for_approval"} />{" "}
            {!proposal.approved && approve && (
              <button disabled={busy} onClick={() => approve(proposal.number)}>
                Approve proposal {proposal.number}
              </button>
            )}
          </td>
        </tr>
      ));

  return (
    <>
      <h2>Steps</h2>
      <table aria-label="Steps">
        <thead>
          <tr>
            <th>Step</th>
            <th>Tool and arguments</th>
            <th className="wide">Result</th>
          </tr>
        </thead>
        <tbody>
          {proposalsAfter(0)}
          {data.steps.flatMap((step, index) => [
            <tr key={index}>
              <td>{index + 1}</td>
              <td>
                <Call call={step} />
              </td>
              <td className="untrusted">{utc(step.result)}</td>
            </tr>,
            ...proposalsAfter(index + 1),
          ])}
        </tbody>
      </table>
    </>
  );
}

function AgentReport({ caseId, attempt }: { caseId: number; attempt: Attempt }) {
  const { data: report, error } = useApi<Report>(`/cases/${caseId}/report`);
  return (
    <section aria-label="Report">
      <h2>
        Report <Source attempt={attempt} />
      </h2>
      <Loading data={report} error={error} />
      {report && (
        <dl className="report">
          <dt>Agent&apos;s claim</dt>
          <dd>{words(report.claim)}</dd>
          <dt>Cause</dt>
          <dd>{words(report.cause)}</dd>
          <dt>Action</dt>
          <dd>{words(report.action)}</dd>
          <dt>Proposal</dt>
          <dd>{report.proposal ? <Call call={report.proposal} /> : "None"}</dd>
          <dt>Evidence</dt>
          <dd>
            {report.evidence.join(", ") || "None"}{" "}
            <Mark of={report.evidence_verified ? "verified" : "not_verified"} />
          </dd>
          {report.check_first && (
            <>
              <dt>Check first</dt>
              <dd className="untrusted">{report.check_first}</dd>
            </>
          )}
        </dl>
      )}
    </section>
  );
}
