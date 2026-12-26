"use client";

import Link from "next/link";

import { type Sensor, useApi, useUser } from "../api";
import { Loading, Mark, Page, utc } from "../ui";

export default function FleetPage() {
  const user = useUser();
  const { data: sensors, error } = useApi<Sensor[]>(user && "/sensors", true);

  return (
    <Page user={user} title="Fleet">
      <Loading data={sensors} error={error} refresh />
      {sensors?.length === 0 && <p>No sensor has reported yet.</p>}
      {sensors && sensors.length > 0 && (
        <table aria-label="Sensors">
          <thead>
            <tr>
              <th>Name</th>
              <th>Status</th>
              <th>Version</th>
              <th className="number">Disk use</th>
              <th className="number">Dropped traffic (pieces, all time)</th>
              <th>Last report</th>
            </tr>
          </thead>
          <tbody>
            {sensors.map((sensor) => (
              <tr key={sensor.id}>
                <td>
                  <Link href={`/sensors/${sensor.id}`}>{sensor.name}</Link>
                </td>
                <td>
                  <Mark of={sensor.status} />
                </td>
                <td>{sensor.version}</td>
                <td className="number">{sensor.disk_used_percent}%</td>
                <td className="number">{sensor.dropped_total.toLocaleString("en-US")}</td>
                <td className="time">{utc(sensor.last_report_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}
