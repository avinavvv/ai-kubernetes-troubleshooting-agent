/** Decorative app mark: a hexagon with a pulse line. */
export default function Logo({ className = "h-11 w-11" }: { className?: string }) {
  return (
    <span
      className={`flex shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-sky-500 to-blue-600 shadow-lg shadow-blue-900/50 ${className}`}
      aria-hidden="true"
    >
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="h-[62%] w-[62%] text-white">
        <path d="M12 2.8 20 7.4v9.2l-8 4.6-8-4.6V7.4z" />
        <path d="M7 12.4h2.4l1.5-3.2 2.4 6 1.4-2.8H17" />
      </svg>
    </span>
  );
}
