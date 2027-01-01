import { useState, useMemo, memo, useRef, useEffect } from "react";
import { parse } from "./vcd";
import { ZoomIn, ZoomOut } from "lucide-react";
function Waves({ data }: { data: string }) {
  const [zoom, z] = useState(1),
    [cursor, c] = useState(0.425),
    [off, toggle] = useState<number[]>([]);
  const result = useMemo(
    () => (data.length > 2000000 ? null : parse(data)),
    [data],
  );
  // Gate-level traces have thousands of internal signals. Keep the name
  // column and time plot on the same window of visible rows.
  const container = useRef<HTMLDivElement>(null);
  const [first, scrollToRow] = useState(0);
  const [pageSize, resize] = useState(48);
  useEffect(() => {
    const page = container.current?.closest(".bottom");
    if (!page) return;
    function update() {
      scrollToRow(Math.max(0, Math.floor(page.scrollTop / 34) - 10));
      resize(Math.ceil(page.clientHeight / 34) + 25);
    }
    const ob = new ResizeObserver(update);
    ob.observe(page);
    page.addEventListener("scroll", update);
    update();
    return () => {
      page.removeEventListener("scroll", update);
      ob.disconnect();
    };
  }, [result]);
  if (
    data.length > 2000000 ||
    (result &&
      result.signals.reduce((n, s) => n + 1 + s.points.length, 0) > 50000)
  )
    return (
      <p>
        Trace too large to preview. Download the VCD or reduce the simulation
        time.
      </p>
    );
  if (!result)
    return (
      <p>
        {data
          ? "Invalid or unsupported VCD"
          : "Run a testbench that writes trace.vcd to inspect signals."}
      </p>
    );
  const { signals, end, scale, unit } = result;
  const start =
    signals.length > 100
      ? Math.min(first, Math.max(0, signals.length - pageSize))
      : 0;
  const visible =
    signals.length > 100 ? signals.slice(start, start + pageSize) : signals;
  const before = start * 34;
  const after = (signals.length - start - visible.length) * 34;
  const time = (x: number) => +(x * end * scale).toFixed(3) + " " + unit;
  return (
    <div className="waves" ref={container}>
      <div className="names">
        <div>
          <button
            aria-label="Zoom out"
            onClick={() => z(Math.max(1, zoom / 2))}
          >
            <ZoomOut />
          </button>
          <button
            aria-label="Zoom in"
            onClick={() => z(Math.min(32, zoom * 2))}
          >
            <ZoomIn />
          </button>
          <b style={{ color: "#f5b75c" }}>{time(cursor)}</b>
        </div>
        <section
          style={{
            paddingTop: before,
            paddingBottom: after,
            background: "none",
          }}
        >
          {visible.map(({ name, points }, index) => {
            const i = start + index;
            return (
              <div key={i} title={name}>
                <input
                  type="checkbox"
                  checked={!off.includes(i)}
                  onChange={() =>
                    toggle(
                      off.includes(i)
                        ? off.filter((x) => x !== i)
                        : [...off, i],
                    )
                  }
                />
                {name}
                <strong>
                  {points.filter(([t]) => t <= cursor * end).pop()?.[1]}
                </strong>
              </div>
            );
          })}
        </section>
      </div>
      <div style={{ overflowX: "auto", flex: 1 }}>
        <section
          style={{
            position: "relative",
            width: zoom * 100 + "%",
            cursor: "crosshair",
          }}
          onClick={(e) =>
            c(
              (e.clientX - e.currentTarget.getBoundingClientRect().left) /
                e.currentTarget.clientWidth,
            )
          }
        >
          <div style={{ display: "flex", height: 34 }}>
            {Array.from({ length: 10 * zoom }, (_, i) => (
              <small key={i} style={{ flex: 1, padding: 7 }}>
                {time(i / (10 * zoom))}
              </small>
            ))}
          </div>
          <div style={{ paddingTop: before, paddingBottom: after }}>
            {visible.map(({ points, bus }, index) => {
              const i = start + index;
              return (
                <div
                  key={i}
                  style={{
                    position: "relative",
                    height: 34,
                    color: ["#47d9ad", "#68afff", "#bc93ff", "#52d7e0"][i % 4],
                  }}
                >
                  {!off.includes(i) &&
                    points.map(([t, v], j) => {
                      const w = (((points[j + 1]?.[0] ?? end) - t) / end) * 100;
                      return (
                        w > 0 && (
                          <span
                            key={j}
                            style={{
                              position: "absolute",
                              top: 7,
                              height: 20,
                              left: (t / end) * 100 + "%",
                              width: w + "%",
                              background: bus
                                ? "color-mix(in srgb,currentColor 10%,transparent)"
                                : "",
                              borderLeft: "1px solid",
                              borderTop: bus || v === "1" ? "1.5px solid" : "",
                              borderBottom:
                                bus || v === "0" ? "1.5px solid" : "",
                              textAlign: "center",
                              overflow: "hidden",
                            }}
                          >
                            {bus ? v : ""}
                          </span>
                        )
                      );
                    })}
                </div>
              );
            })}
          </div>
          <i
            style={{
              position: "absolute",
              left: cursor * 100 + "%",
              insetBlock: 0,
              borderLeft: "2px solid #efae51",
            }}
          />
        </section>
      </div>
    </div>
  );
}

export default memo(Waves);
