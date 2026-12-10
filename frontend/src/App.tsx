import { useState } from 'react';
import HealthStatus from './components/HealthStatus';
import Workspace from './components/Workspace';
import Arrow from './components/Arrow';

const faqs = [
  [
    'What does Confirmed mean?',
    'The proposed item has an exact quotation from the request or a verified client answer. It is still a proposal, not an approved commitment. A matching quotation alone does not prove the interpretation is correct.',
  ],
  [
    'Does BriefReady fill in the gaps?',
    'No. Unstated decisions stay Missing, and vague wording stays Unclear. You decide what belongs in the project.',
  ],
  [
    'Where is my request processed?',
    'By default, analysis runs locally with offline demo rules. If the server is configured with Google Gemini, Groq, OpenAI or Claude, your request is sent to that provider. The analysis identifies which provider was used.',
  ],
  [
    'Can I generate an approved brief yet?',
    'Yes. Build a draft while questions are open, review its evidence, and approve the confirmed fields when they are ready.',
  ],
];

export default function App() {
  const [processing, setProcessing] = useState<{
    provider: string;
    evidenceFallback: boolean;
  } | null>(null);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [exampleVersion, setExampleVersion] = useState(0);
  return (
    <>
      <a className="skip-link" href="#workspace">
        Skip to workspace
      </a>
      <header className="nav">
        <div className="wrap nav-inner">
          <a className="brand" href="#top">
            <span className="brand-mark" aria-hidden="true">
              b.
            </span>
            BriefReady
          </a>
          <nav aria-label="Primary" className="desktop-nav">
            <a href="#method">The approach</a>
            <a href="#workspace">Workspace</a>
            <a href="#faq">Questions</a>
          </nav>
          <a className="button small" href="#workspace">
            Start with a request <Arrow />
          </a>
          <button
            className="menu-toggle"
            aria-label={menuOpen ? 'Close menu' : 'Open menu'}
            aria-expanded={menuOpen}
            aria-controls="mobile-menu"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            {menuOpen ? 'Close' : 'Menu'}
          </button>
        </div>
        {menuOpen && (
          <nav id="mobile-menu" aria-label="Mobile" className="mobile-nav">
            {[
              ['#method', 'The approach'],
              ['#workspace', 'Workspace'],
              ['#faq', 'Questions'],
            ].map(([href, text]) => (
              <a href={href} key={href} onClick={() => setMenuOpen(false)}>
                {text}
              </a>
            ))}
          </nav>
        )}
      </header>
      <main>
        <section className="hero blueprint" id="top">
          <span className="registration" aria-hidden="true">
            +
          </span>
          <div className="wrap hero-grid">
            <div className="hero-copy">
              <p className="eyebrow">
                <span className="tag">EARLY BUILD</span> A clearer starting
                point.
              </p>
              <h1>
                <span>Good work.</span>
                <span>Starts with</span>
                <span>
                  clear scope<span className="muted-dot">.</span>
                </span>
              </h1>
              <p className="lede">
                Turn a vague client request into facts you can trace and
                decisions you still need to make.
              </p>
              <div className="actions">
                <a className="button" href="#workspace">
                  Analyse your request <Arrow />
                </a>
                <a
                  className="button ghost"
                  href="#workspace"
                  onClick={() => setExampleVersion((value) => value + 1)}
                >
                  Try the example <Arrow />
                </a>
              </div>
              <p className="fine">
                Your words are the source. Your judgment is the authority.
              </p>
            </div>
            <figure className="example-figure">
              <figcaption className="mono figure-label">
                FIG. 01 / FROM VAGUE TO VISIBLE
              </figcaption>
              <div className="example-sheet">
                <div className="sheet-bar">
                  <span className="mono">REQUEST / 001</span>
                  <span className="tag">ILLUSTRATIVE EXAMPLE</span>
                </div>
                <blockquote>
                  “Build a <span className="underlined">modern</span> website{' '}
                  <span className="underlined">quickly</span>.”
                </blockquote>
                <div className="sample-counts">
                  {[
                    ['01', 'Confirmed'],
                    ['02', 'Unclear'],
                    ['03', 'Missing'],
                  ].map(([n, label]) => (
                    <div key={n}>
                      <strong>{n}</strong>
                      <span>{label}</span>
                    </div>
                  ))}
                </div>
                {[
                  ['✓', 'Website', '“website”', 'Confirmed'],
                  ['?', 'Visual style', '“modern”', 'Unclear'],
                  ['–', 'Page list', 'No source evidence', 'Missing'],
                ].map(([symbol, label, quote, status]) => (
                  <div className="sample-row" key={label}>
                    <span className="status-symbol" aria-hidden="true">
                      {symbol}
                    </span>
                    <span>
                      {label}
                      <small>{quote}</small>
                    </span>
                    <span className={`badge ${status.toLowerCase()}`}>
                      {status}
                    </span>
                  </div>
                ))}
                <div className="sheet-bottom mono">
                  <span>PROPOSALS, NOT COMMITMENTS</span>
                  <Arrow />
                </div>
              </div>
              <p className="figure-note mono">
                EXACT WORDS. VISIBLE GAPS. HUMAN DECISIONS.
              </p>
            </figure>
          </div>
          <div className="wrap">
            <div className="principles">
              {[
                ['01', 'Capture the original'],
                ['02', 'Check the evidence'],
                ['03', 'Keep decisions human'],
              ].map(([n, title]) => (
                <div key={n}>
                  <span className="mono">{n} /</span>
                  <span>{title}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
        <section className="method wrap" id="method">
          <div>
            <p className="mono muted">THE APPROACH / LESS GUESSWORK</p>
            <h2>
              Clarity before
              <br />
              commitment.
            </h2>
          </div>
          <div className="method-rows">
            {[
              [
                '01',
                'Keep the original intact.',
                'Start with the client’s own words. The source request is preserved exactly as written.',
              ],
              [
                '02',
                'Separate facts from gaps.',
                'See what is stated, what is vague, and which decisions have not been supplied.',
              ],
              [
                '03',
                'Follow the quotation.',
                'Inspect exact supporting words and source positions. Every analysis item remains a proposal.',
              ],
            ].map(([n, title, description]) => (
              <article key={n}>
                <span className="mono muted">{n}</span>
                <div>
                  <h3>{title}</h3>
                  <p>{description}</p>
                </div>
                <Arrow />
              </article>
            ))}
          </div>
        </section>
        <section className="workspace-section" id="workspace">
          <div className="wrap">
            <div className="workspace-heading">
              <div>
                <p className="mono">THE WORKSPACE / CAPTURE & ANALYSE</p>
                <h2>Bring the messy first draft.</h2>
              </div>
              <span className="tag">HUMAN REVIEW REQUIRED</span>
            </div>
            <Workspace
              exampleVersion={exampleVersion}
              voiceEnabled={voiceEnabled}
              processing={processing}
            />
          </div>
        </section>
        <section className="faq wrap" id="faq">
          <div>
            <p className="mono muted">A FEW THINGS TO KNOW</p>
            <h2>
              Clear from
              <br />
              the start.
            </h2>
          </div>
          <div>
            {faqs.map(([question, answer]) => (
              <details key={question}>
                <summary>
                  {question}
                  <span aria-hidden="true">+</span>
                </summary>
                <p>{answer}</p>
              </details>
            ))}
          </div>
        </section>
      </main>
      <footer>
        <div className="wrap">
          <div className="footer-top">
            <a className="brand" href="#top">
              <span className="brand-mark" aria-hidden="true">
                b.
              </span>
              BriefReady
            </a>
            <p>The AI proposes. People decide.</p>
            <a href="#workspace">Back to workspace ↑</a>
          </div>
          <HealthStatus
            onVoiceEnabled={setVoiceEnabled}
            onProcessing={setProcessing}
          />
          <div className="footer-bottom mono">
            <span>BUILT FOR THE CONVERSATION BEFORE THE PROJECT.</span>
            <span>CAPTURE / ANALYSE / REVIEW</span>
          </div>
        </div>
      </footer>
    </>
  );
}
