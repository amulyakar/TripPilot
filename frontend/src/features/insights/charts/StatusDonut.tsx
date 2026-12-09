import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';

import type { Slice } from '../insightsModel';
import { useChartTheme } from '../useChartTheme';
import { TooltipCard } from './ChartTooltip';

/** How trips ended. The total sits in the hole; the legend beside it is the real reading. */
export default function StatusDonut({ slices, total }: { slices: Slice[]; total: number }) {
  const theme = useChartTheme();

  return (
    <div className="relative">
      <ResponsiveContainer width="100%" height={200}>
        <PieChart accessibilityLayer={false}>
          <Pie
            data={slices}
            dataKey="value"
            nameKey="label"
            innerRadius={62}
            outerRadius={90}
            paddingAngle={slices.length > 1 ? 3 : 0}
            cornerRadius={5}
            stroke="none"
            startAngle={90}
            endAngle={-270}
            isAnimationActive={false}
          >
            {slices.map((slice) => (
              <Cell key={slice.key} fill={theme.color(slice.token)} />
            ))}
          </Pie>
          <Tooltip
            content={({ active, payload }) => {
              const slice = payload?.[0]?.payload as Slice | undefined;
              if (!active || !slice) return null;
              return (
                <TooltipCard
                  title={slice.label}
                  rows={[
                    { label: 'Trips', value: slice.value, color: theme.color(slice.token) },
                    { label: 'Share', value: `${Math.round(slice.share * 100)}%` },
                  ]}
                />
              );
            }}
          />
        </PieChart>
      </ResponsiveContainer>
      <div className="pointer-events-none absolute inset-0 grid place-items-center">
        <div className="text-center">
          <p className="tabular font-display text-4xl font-light leading-none text-fg">{total}</p>
          <p className="mt-1 font-mono text-2xs uppercase tracking-wider text-fg-3">{total === 1 ? 'trip' : 'trips'}</p>
        </div>
      </div>
    </div>
  );
}
