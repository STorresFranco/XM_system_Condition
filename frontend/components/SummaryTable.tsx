import type { ReactNode } from "react";

export type SummaryRow = { id: string; name: ReactNode; note?: string; cells: ReactNode[] };

/** First column is the row's name; the rest are text or numbers. */
export function SummaryTable({ caption, columns, rows }: { caption: string; columns: string[]; rows: SummaryRow[] }) {
  return (
    <div className="table-scroll">
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{columns.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <th scope="row">{row.name}{row.note && <small>{row.note}</small>}</th>
              {row.cells.map((cell, index) => <td key={columns[index + 1]}>{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
