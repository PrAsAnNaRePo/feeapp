export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center px-5 py-12">
      <div className="w-full max-w-[380px]">
        <p className="display mb-10 text-[22px] text-accent">FeeLink</p>
        {children}
      </div>
    </main>
  );
}
