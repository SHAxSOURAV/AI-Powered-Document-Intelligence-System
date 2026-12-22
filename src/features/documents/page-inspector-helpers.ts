const SOURCE_LABELS: Record<string, string> = {
  digital_pdf: "Digital text",
  hybrid: "Hybrid",
  ocr_tier1: "OCR",
  ocr_tier2_vision: "Vision OCR",
  deferred_ocr: "Pending OCR",
};

export function formatSourceLabel(raw: string): string {
  return SOURCE_LABELS[raw] ?? raw.replaceAll("_", " ");
}

function makeKeyedRows(table: string[][], prefix: string) {
  const rowCounts = new Map<string, number>();
  return table.slice(0, 50).map((row, rowPos) => {
    const rawRowKey = row.join("\u001f");
    const rowSeen = (rowCounts.get(rawRowKey) ?? 0) + 1;
    rowCounts.set(rawRowKey, rowSeen);
    const cellCounts = new Map<string, number>();
    const rowKey = `${prefix}-r-${rawRowKey}-${rowSeen}`;
    const cells = row.map((value) => {
      const cellSeen = (cellCounts.get(value) ?? 0) + 1;
      cellCounts.set(value, cellSeen);
      return { key: `${rowKey}-c-${value}-${cellSeen}`, value };
    });
    return { key: rowKey, isHeader: rowPos === 0, cells };
  });
}

export function makeKeyedTables(tables: string[][][], pageId: string) {
  const tableCounts = new Map<string, number>();
  return tables.map((table) => {
    const signature = table
      .slice(0, 3)
      .map((row) => row.join("\u001f"))
      .join("\u001e");
    const tableSeen = (tableCounts.get(signature) ?? 0) + 1;
    tableCounts.set(signature, tableSeen);
    const tableKey = `${pageId}-t-${signature}-${tableSeen}`;
    return { key: tableKey, rows: makeKeyedRows(table, tableKey) };
  });
}
