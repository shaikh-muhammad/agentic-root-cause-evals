"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { type SensorFile, useApi, useUser } from "../../../api";
import { Loading, Mark, Page } from "../../../ui";

export default function FilesPage() {
  const { id } = useParams<{ id: string }>();
  const user = useUser();
  const path = `/sensors/${id}/files`;
  const { data: files, error } = useApi<SensorFile[]>(user && path, true);

  return (
    <Page user={user} title={`Files of ${id}`}>
      <p>
        <Link href={`/sensors/${id}`}>Back to the sensor</Link>
      </p>
      <Loading data={files} error={error} refresh />
      {files?.length === 0 && <p>This sensor has no files.</p>}
      {files && files.length > 0 && (
        <>
          <table aria-label="Files">
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Type</th>
                <th className="number">Size (bytes)</th>
                <th>Complete</th>
                <th className="number">Entropy (bits per byte)</th>
                <th>Alert</th>
              </tr>
            </thead>
            <tbody>
              {files.map((file) => (
                <tr key={file.id}>
                  <td className="time">{file.id}</td>
                  <td className="untrusted">{file.name}</td>
                  <td className="untrusted">{file.type}</td>
                  <td className="number">{file.size.toLocaleString("en-US")}</td>
                  <td>
                    <Mark of={file.complete ? "complete" : "incomplete"} />
                  </td>
                  <td className="number">
                    {file.entropy === null ? "No score" : file.entropy.toFixed(2)}
                  </td>
                  <td>{file.alert ? <Mark of={file.alert} /> : "None"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">
            The size of an incomplete file is what has arrived so far. It gets no score.
          </p>
        </>
      )}
    </Page>
  );
}
