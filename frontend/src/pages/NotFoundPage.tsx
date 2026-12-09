import { Compass, Ticket as TicketIcon } from 'lucide-react';
import { Link } from 'react-router-dom';

import { Button } from '@/ui/Button';
import { Barcode } from '@/ui/travel/Barcode';
import { RouteLine } from '@/ui/travel/RouteLine';
import { Stamp } from '@/ui/travel/Stamp';
import { Ticket } from '@/ui/travel/Ticket';

/** "Off the map": a short, charming dead end with a way home. */
export default function NotFoundPage() {
  return (
    <div className="grid min-h-[calc(100svh-4rem)] place-items-center bg-bg px-4 py-12">
      <div className="w-full max-w-2xl text-center">
        <p className="font-mono text-2xs font-medium uppercase tracking-[0.2em] text-brand">Error 404</p>
        <h1 className="mt-3 font-display-soft text-[40px] font-medium leading-[1.08] text-fg md:text-[56px]">
          This page is off the map.
        </h1>
        <p className="mx-auto mt-4 max-w-md text-base leading-7 text-fg-2">
          The link may be old, or the address mistyped. Let us get you back on course.
        </p>

        <div className="mt-10 text-left">
          <Ticket
            tone="brand"
            stamp={<Stamp tone="danger">Diverted</Stamp>}
            main={
              <div className="flex flex-col gap-5 pr-2 pt-1">
                <p className="font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">Flight TP 404 &middot; Boarding pass</p>
                <RouteLine
                  from="HERE"
                  to="???"
                  fromLabel="Where you are"
                  toLabel="Not on any map"
                  duration="Route not found"
                  animated
                />
              </div>
            }
            stub={
              <div className="flex h-full flex-col justify-between gap-4">
                <div>
                  <p className="font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">Status</p>
                  <p className="mt-1 font-display text-xl font-medium text-fg">Off the map</p>
                </div>
                <Barcode value="trippilot-404-off-the-map" className="max-w-[160px]" />
              </div>
            }
          />
        </div>

        <div className="mt-10 flex flex-wrap justify-center gap-3">
          <Button asChild variant="primary" size="lg" leftIcon={Compass}>
            <Link to="/">Back to planning</Link>
          </Button>
          <Button asChild variant="outline" size="lg" leftIcon={TicketIcon}>
            <Link to="/trips">My trips</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}
