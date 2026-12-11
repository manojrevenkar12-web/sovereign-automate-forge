import { Claims } from "./features/claims/Claims";
import { Designs } from "./features/designs/Designs";
import { Hero } from "./features/hero/Hero";
import { Traces } from "./features/traces/Traces";
import { Weeks } from "./features/weeks/Weeks";
import { Workflows } from "./features/workflows/Workflows";
import { type Results, useJson } from "./shared/data";
import { EmptyState, ErrorState, Skeleton } from "./shared/ui";
import "./app.css";

export function App() {
  const res = useJson<Results>("./data/results.json", (d) => !d.designs?.length);
  if (res.state === "loading") return <Skeleton label="Loading the study results" />;
  if (res.state === "error") return <ErrorState message={res.message} onRetry={res.retry} />;
  if (res.state === "empty") return <EmptyState title="No results yet">Run <code>saf dev</code> and <code>saf export</code> to produce them.</EmptyState>;
  const r = res.data;
  return (
    <main>
      <Hero r={r} />
      <Designs r={r} />
      <Weeks r={r} />
      <Workflows r={r} />
      <Traces r={r} />
      <Claims r={r} />
      <footer className="foot">
        Simulated tenants and models; real runtime, tools, guards and compiler. Source: <a href="https://github.com/manojrevenkar12-web/sovereign-automate-forge">github.com/manojrevenkar12-web/sovereign-automate-forge</a>
      </footer>
    </main>
  );
}
