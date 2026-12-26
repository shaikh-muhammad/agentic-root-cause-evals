"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type SubmitEvent, useState } from "react";

import { call, type Case, type SensorDetail, useApi, useUser } from "../../api";
import { ErrorMessage, Loading, Mark, Page, utc, words } from "../../ui";

export default function SensorPage() {
  const { id } = useParams<{ id: string }>();
  const user = useUser();
  const { data: sensor, error } = useApi<SensorDetail>(user && `/sensors/${id}`, true);
  const isOffline = sensor?.status === "offline";
  const atLastReport = isOffline ? " at the last report" : "";

  return (
    <Page user={user} title={sensor ? `${sensor.name} (${sensor.id})` : `Sensor ${id}`}>
      <Loading data={sensor} error={error} refresh />
      {sensor && (
        <>
          <dl className="facts">
            <div>
              <dt>Status</dt>
              <dd>
                <Mark of={sensor.status} />
              </dd>
            </div>
            <div>
              <dt>Version</dt>
              <dd>{sensor.version}</dd>
            </div>
            <div>
              <dt>Last report</dt>
              <dd className="time">{utc(sensor.last_report_at)}</dd>
            </div>
            <div>
              <dt>Connection{atLastReport}</dt>
              <dd>
                <Mark
                  of={sensor.connection_verified ? "verified" : "not_verified"}
                  old={isOffline}
                />
              </dd>
            </div>
            <div>
              <dt>Files</dt>
              <dd>
                <Link href={`/sensors/${sensor.id}/files`}>Files of this sensor</Link>
              </dd>
            </div>
          </dl>
          {isOffline && (
            <p className="note">
              No report for 60 seconds or more. Everything here is from the last report.
            </p>
          )}
          <div className="columns">
            <section>
              <h2>Checks{atLastReport}</h2>
              <table aria-label="Checks">
                <thead>
                  <tr>
                    <th>Check</th>
                    <th>Result</th>
                    <th>Reading</th>
                  </tr>
                </thead>
                <tbody>
                  {sensor.checks.map((check) => (
                    <tr key={check.name}>
                      <td>{words(check.name)}</td>
                      <td>
                        <Mark of={check.result} old={isOffline} />
                      </td>
                      <td>{utc(check.reading)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
            <section>
              <h2>Latest case</h2>
              <LatestCase id={sensor.latest_case_id} />
              {user?.role === "engineer" && <OpenCase sensorId={sensor.id} />}
            </section>
          </div>
          <h2>Recent logs, newest first</h2>
          <table aria-label="Recent logs">
            <thead>
              <tr>
                <th>Time</th>
                <th>Level</th>
                <th>ID</th>
                <th className="wide">Message</th>
              </tr>
            </thead>
            <tbody>
              {sensor.logs.toReversed().map((log) => (
                <tr key={log.id}>
                  <td className="time">{utc(log.time)}</td>
                  <td>{log.level}</td>
                  <td className="time">{log.id}</td>
                  <td>{utc(log.message)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Page>
  );
}

function LatestCase({ id }: { id: number | null }) {
  const path = id === null ? null : `/cases/${id}`;
  const { data: latest, error } = useApi<Case>(path, true);
  if (id === null) return <p>This sensor has no case yet.</p>;
  return (
    <>
      <p>
        <Link href={`/cases/${id}`}>Case {id}</Link> {latest && <Mark of={latest.state} />}
      </p>
      {latest && <p className="untrusted">{latest.description}</p>}
      <ErrorMessage>{error}</ErrorMessage>
    </>
  );
}

function OpenCase({ sensorId }: { sensorId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function open(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const description = new FormData(event.currentTarget).get("description");
    setBusy(true);
    setError("");
    try {
      const opened = await call<Case>("/cases", { sensor_id: sensorId, description });
      router.push(`/cases/${opened.id}`);
    } catch (error) {
      setError((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={open}>
      <h2>Open a case</h2>
      <label>
        Short description
        <textarea name="description" rows={2} maxLength={500} required />
      </label>
      <ErrorMessage>{error}</ErrorMessage>
      <button disabled={busy}>Open case</button>
    </form>
  );
}
