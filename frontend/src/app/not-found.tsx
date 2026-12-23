import Link from "next/link";
import { Mark } from "@/components/brand";

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center p-6 text-center">
      <div>
        <Mark className="mx-auto mb-6 h-14 w-[70px]" />
        <h1 className="text-2xl font-semibold">There is no page at this address</h1>
        <p className="mt-2 text-soft">It may have been moved, or it may belong to another project.</p>
        <Link href="/overview" className="mt-6 inline-block rounded-md bg-gold px-5 py-2.5 font-semibold text-[#1c1202]">Go to the overview</Link>
      </div>
    </main>
  );
}
