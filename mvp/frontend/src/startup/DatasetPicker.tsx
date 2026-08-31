/* Intro screen for the ontology connection experiment (decision F-Q4).

   Two scenarios share one UI. Rather than mixing them, the user picks one up front and the whole
   interface then belongs to that scenario. A proper account/login model is out of scope for now,
   so the choice is a click and is remembered per browser. */

import { DATASETS, type DatasetId, setActiveDataset } from '../config';

export function DatasetPicker({ onPick }: { onPick: (id: DatasetId) => void }) {
  const choose = (id: DatasetId) => {
    setActiveDataset(id);
    onPick(id);
  };

  return (
    <div className="dspick">
      <div className="dspick-head">
        <div className="dspick-title">Manju</div>
        <div className="dspick-sub">Choose a scenario to explore</div>
      </div>
      <div className="dspick-grid">
        {(Object.keys(DATASETS) as DatasetId[]).map((id) => {
          const dataset = DATASETS[id];
          return (
            <button
              key={id}
              className="dspick-card"
              style={{ ['--ds-accent' as string]: dataset.accent }}
              onClick={() => choose(id)}
            >
              <span className="dspick-emoji" aria-hidden="true">{dataset.emoji}</span>
              <span className="dspick-name">{dataset.name}</span>
              <span className="dspick-tagline">{dataset.tagline}</span>
              <span className="dspick-blurb">{dataset.blurb}</span>
              <span className="dspick-go">Open {dataset.emoji}</span>
            </button>
          );
        })}
      </div>
      <div className="dspick-foot">
        You can switch scenarios later from the header. Each one loads its own database.
      </div>
    </div>
  );
}
