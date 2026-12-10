import { Link } from 'react-router-dom';
import { LEGAL_DOCUMENTS } from '../content/legal';

export default function LegalLinks({ className = '' }: { className?: string }) {
  return (
    <nav className={`flex flex-wrap items-center justify-center gap-x-3 gap-y-1 ${className}`} aria-label="Documentos legales">
      {LEGAL_DOCUMENTS.map((doc) => (
        <Link key={doc.id} to={doc.path} className="underline underline-offset-2 hover:text-slate-800">
          {doc.navLabel}
        </Link>
      ))}
    </nav>
  );
}
