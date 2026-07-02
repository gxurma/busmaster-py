import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/")({
  component: Index,
});

const features = [
  "Live CAN / CAN FD trace with virtualized table",
  "DBC database load, edit and save (cantools)",
  "Signal Watch with per-signal selection",
  "Zoomable live signal graph (pure QPainter)",
  "Logging to ASC / CSV / BLF / BUSMASTER text",
  "Size-based log rotation with continuous time",
  "Kvaser (CANlib) & IXXAT (VCI V4) drivers + simulator",
];

function Index() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto flex max-w-2xl flex-col gap-8 px-6 py-20">
        <header className="flex flex-col gap-3">
          <span className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
            Desktop application
          </span>
          <h1 className="text-4xl font-bold tracking-tight">BUSMASTER-Py</h1>
          <p className="text-lg text-muted-foreground">
            A cross-platform Python 3 + PyQt5 rewrite of BUSMASTER for CAN and
            CAN&nbsp;FD analysis. Runs anywhere Python 3 and PyQt5 are installed.
          </p>
        </header>

        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Features
          </h2>
          <ul className="flex flex-col gap-2">
            {features.map((f) => (
              <li key={f} className="flex items-start gap-2 text-sm">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
                <span>{f}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Run it
          </h2>
          <pre className="overflow-x-auto rounded-lg border border-border bg-muted p-4 text-sm">
            <code>{`pip install PyQt5 cantools\npython -m busmaster_py`}</code>
          </pre>
          <p className="text-sm text-muted-foreground">
            The desktop app lives in the <code>busmaster_py/</code> package. This
            page is only the project&apos;s hosted landing page — the tool itself
            is a native PyQt5 application.
          </p>
        </section>
      </div>
    </main>
  );
}
