"use client";

import Link from "next/link";

import { type AuditEntry, useApi, useUser } from "../api";
import { Loading, Page, utc, words } from "../ui";

// The most that the API gives. It has no further pages.
const LIMIT = 500;

export default function AuditPage() {
  const user = useUser();
  const { data: entries, error } = useApi<AuditEntry[]>(user && `/audit?limit=${LIMIT}`);

  return (
    <Page user={user} title="Audit log">
      <Loading data={entries} error={error} />
      {entries?.length === LIMIT && <p>Showing the newest {LIMIT} entries.</p>}
      {entries && (
        <table aria-label="Audit entries">
          <thead>
            <tr>
              <th>Time</th>
              <th>Who</th>
              <th>What</th>
              <th>Case</th>
              <th className="wide">Detail</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={entry.id}>
                <td className="time">{utc(entry.time)}</td>
                <td>{entry.who}</td>
                <td className="time">{words(entry.what)}</td>
                <td className="time">
                  {entry.case_id !== null && (
                    <Link href={`/cases/${entry.case_id}`}>Case {entry.case_id}</Link>
                  )}
                </td>
                <td className="untrusted">{entry.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}
