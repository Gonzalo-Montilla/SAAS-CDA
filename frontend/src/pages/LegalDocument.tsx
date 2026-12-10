import { Link } from 'react-router-dom';
import { legalDocumentById, type LegalBlock } from '../content/legal';
import LegalLinks from '../components/LegalLinks';
import cdaLogo from '../assets/logo-cdasoft-header.png';
import prometheusLogo from '../assets/logo-prometheus.png';
import loginWatermarkIcon from '../assets/icono-marca-agua.png';

function Block({ block }: { block: LegalBlock }) {
  if (block.type === 'p') {
    return <p className="text-sm leading-6 text-slate-700">{block.text}</p>;
  }
  if (block.type === 'list') {
    return (
      <ol className="list-decimal space-y-2 pl-5 text-sm leading-6 text-slate-700">
        {block.items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ol>
    );
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200">
      <table className="min-w-full text-left text-sm text-slate-700">
        <thead className="bg-slate-50 text-slate-900">
          <tr>
            {block.headers.map((header) => (
              <th key={header} className="px-3 py-2 font-semibold">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row) => (
            <tr key={row.join('|')} className="border-t border-slate-200 align-top">
              {row.map((cell, index) => (
                <td key={`${index}-${cell}`} className="px-3 py-2">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function LegalDocument({ docId }: { docId: string }) {
  const doc = legalDocumentById(docId);
  if (!doc) {
    return null;
  }

  return (
    <div className="corporate-shell text-slate-900">
      <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden" aria-hidden>
        <img
          src={loginWatermarkIcon}
          alt=""
          className="absolute left-0 top-1/2 w-[min(125vw,720px)] sm:w-[min(118vw,880px)] lg:w-[min(102vw,1020px)] max-w-none h-auto -translate-y-1/2 -translate-x-[6%] sm:-translate-x-[10%] lg:-translate-x-[14%] opacity-[0.14] mix-blend-multiply select-none"
        />
      </div>
      <div className="relative z-10">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-4 px-4 py-3">
          <div className="flex min-w-0 items-center gap-4 sm:gap-6">
            <img src={cdaLogo} alt="CDASOFT" className="h-14 w-auto sm:h-20 object-contain" />
            <img
              src={prometheusLogo}
              alt="Prometheus Tech"
              className="h-14 w-auto sm:h-20 object-contain"
            />
          </div>
          <Link to="/login" className="shrink-0 text-sm font-semibold text-slate-700 underline underline-offset-2">
            Ingresar
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-8">
        <article className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{doc.kicker}</p>
          <h1 className="mt-2 text-2xl font-bold text-slate-900">{doc.title}</h1>
          <p className="mt-2 text-sm text-slate-500">{doc.meta}</p>
          <div className="mt-6 space-y-4">
            {doc.intro.map((paragraph) => (
              <p key={paragraph} className="text-sm leading-6 text-slate-700">
                {paragraph}
              </p>
            ))}
          </div>
          <div className="mt-8 space-y-8">
            {doc.sections.map((section) => (
              <section key={section.title} className="space-y-3">
                <h2 className="text-base font-bold text-slate-900">{section.title}</h2>
                {section.blocks.map((block, index) => (
                  <Block key={`${section.title}-${index}`} block={block} />
                ))}
              </section>
            ))}
          </div>
          <p className="mt-8 border-t border-slate-200 pt-4 text-sm text-slate-600">{doc.closing}</p>
        </article>
        <div className="mt-6 text-center text-xs text-slate-500">
          <LegalLinks />
        </div>
      </main>
      </div>
    </div>
  );
}
