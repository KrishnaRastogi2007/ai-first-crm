import React from "react";

const number = new Intl.NumberFormat();
const weekShades = ["#474747", "#777777", "#a5a5a5", "#d5d5d5", "#ffffff"];
const sentimentColors = { positive: "#f4f4f4", mixed: "#a5a5a5", negative: "#595959", neutral: "#777777" };

export function ProductTrend({ products, weekLabels }) {
  const maximum = Math.max(1, ...products.map(product => product.discussions));
  return <section className="analytics-card analytics-products" aria-labelledby="pitch-heading">
    <header className="analytics-chart-heading">
      <div><h2 id="pitch-heading">Product-wise pitch trend</h2><p>Top 8 products by recorded discussions</p></div>
      <span className="analytics-unit">Interactions</span>
    </header>
    {products.length ? <>
      <div className="analytics-product-list">
        {products.map(product => <div className="analytics-product" key={product.product_id}>
          <div className="analytics-product-name"><strong>{product.name}</strong><small>Product ID {product.product_id}</small></div>
          <div className="analytics-track" role="img" aria-label={`${product.name}: ${product.discussions} discussions. ${product.weeks.map((count, i) => `${weekLabels[i]}: ${count}`).join(", ")}`}>
            <div className="analytics-product-bar" style={{ width: `${product.discussions / maximum * 100}%` }}>
              {product.weeks.map((count, index) => count > 0 && <span key={index}
                title={`${weekLabels[index]}: ${number.format(count)}`}
                style={{ flex: count, background: weekShades[index] }} />)}
            </div>
          </div>
          <strong className="analytics-bar-value">{number.format(product.discussions)}</strong>
        </div>)}
      </div>
      <div className="analytics-legend" aria-label="Weekly segments">
        {weekLabels.map((label, index) => <span key={label}><i style={{ background: weekShades[index] }} /> {label}</span>)}
      </div>
    </> : <p className="analytics-empty">No product discussions in this period.</p>}
  </section>;
}

export function SentimentChart({ sentiment }) {
  const entries = Object.entries(sentimentColors).map(([key, color]) => ({ key, color, value: sentiment[key] }));
  const recorded = entries.reduce((total, entry) => total + entry.value, 0);
  let progress = 0;
  const segments = entries.filter(entry => entry.value).map(entry => {
    const from = progress;
    progress += entry.value / recorded * 100;
    return `${entry.color} ${from}% ${progress}%`;
  });
  return <section className="analytics-card analytics-sentiment" aria-labelledby="sentiment-heading">
    <header className="analytics-chart-heading"><div><h2 id="sentiment-heading">Sentiment breakdown</h2><p>Recorded HCP feedback in the selected period</p></div></header>
    <div className="analytics-sentiment-chart">
      <div className="analytics-donut" role="img" aria-label={`${number.format(recorded)} recorded sentiments. ${entries.map(entry => `${entry.key}: ${entry.value}`).join(", ")}`}
        style={{ background: recorded ? `conic-gradient(${segments.join(",")})` : "#333333" }}>
        <div><strong>{number.format(recorded)}</strong><span>Recorded</span></div>
      </div>
      <div className="analytics-sentiment-legend">
        {entries.map(entry => <div key={entry.key}><i style={{ background: entry.color }} /><span>{entry.key}</span><strong>{number.format(entry.value)}</strong><small>{recorded ? Math.round(entry.value / recorded * 100) : 0}%</small></div>)}
      </div>
    </div>
    <p className="analytics-chart-note">{number.format(sentiment.unrecorded)} interactions without recorded sentiment</p>
    {!recorded && <p className="analytics-empty">No sentiment has been recorded for this period.</p>}
  </section>;
}

export function RepLeaderboard({ representatives }) {
  const maximum = Math.max(1, ...representatives.map(rep => Math.max(rep.meetings, rep.completed_followups)));
  return <section className="analytics-card analytics-leaderboard" aria-labelledby="leaderboard-heading">
    <header className="analytics-chart-heading"><div><h2 id="leaderboard-heading">Rep performance leaderboard</h2><p>Top 10 field representatives by meetings and recorded follow-up completions</p></div>
      <div className="analytics-legend"><span><i className="analytics-meetings-color" /> Meetings</span><span><i className="analytics-completions-color" /> Completed follow-ups</span></div></header>
    {representatives.length ? <div className="analytics-rep-table">
      <div className="analytics-rep-header"><span>Rank & representative</span><span>Meetings</span><span>Completed follow-ups</span></div>
      {representatives.map((rep, index) => <div className="analytics-rep-row" key={rep.user_id}>
        <div className="analytics-rep-name"><span className="analytics-rank">{index + 1}</span><div><strong>{rep.name}</strong><small>User ID {rep.user_id}{rep.is_active ? "" : " · Inactive"}</small></div></div>
        <div className="analytics-rep-metric"><div className="analytics-track" aria-hidden="true"><span className="analytics-meetings-color" style={{ width: `${rep.meetings / maximum * 100}%` }} /></div><strong>{number.format(rep.meetings)}</strong></div>
        <div className="analytics-rep-metric"><div className="analytics-track" aria-hidden="true"><span className="analytics-completions-color" style={{ width: `${rep.completed_followups / maximum * 100}%` }} /></div><strong>{number.format(rep.completed_followups)}</strong></div>
      </div>)}
    </div> : <p className="analytics-empty">No representative activity in this period.</p>}
    <p className="analytics-chart-note">Completions are counted from recorded status changes by the representative; each follow-up is counted once per representative per reporting period.</p>
  </section>;
}
