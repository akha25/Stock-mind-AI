import Link from "next/link";
export default function NotFound() {
  return (
    <div className="grid min-h-screen place-items-center p-6 text-center">
      <div><h1 className="text-3xl font-bold">Page not found</h1>
        <p className="mt-2 text-muted">That page doesn&apos;t exist.</p>
        <Link href="/dashboard" className="mt-6 inline-block rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white">Go to dashboard</Link></div>
    </div>
  );
}
