import { useId } from 'react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import type { DayPoint } from '../insightsModel';
import { useChartTheme } from '../useChartTheme';
import { TooltipCard } from './ChartTooltip';

/** Trips started per day. The line is the brand coral; the fill fades to nothing. */
export default function TripsAreaChart({ points }: { points: DayPoint[] }) {
  const theme = useChartTheme();
  const gradientId = `trips-fill-${useId().replace(/:/g, '')}`;
  const brand = theme.color('brand');
  const max = Math.max(1, ...points.map((p) => p.count));

  return (
    <ResponsiveContainer width="100%" height={260}>
      <AreaChart data={points} margin={{ top: 12, right: 12, left: 0, bottom: 0 }} accessibilityLayer={false}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={brand} stopOpacity={0.4} />
            <stop offset="100%" stopColor={brand} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke={theme.color('line', 0.14)} strokeDasharray="3 6" />
        <XAxis
          dataKey="label"
          tickLine={false}
          axisLine={false}
          tickMargin={10}
          minTickGap={28}
          tick={{ fill: theme.color('fg-3'), fontSize: 11 }}
        />
        <YAxis
          allowDecimals={false}
          domain={[0, Math.max(3, max)]}
          tickLine={false}
          axisLine={false}
          width={28}
          tick={{ fill: theme.color('fg-3'), fontSize: 11 }}
        />
        <Tooltip
          cursor={{ stroke: theme.color('line', 0.35), strokeDasharray: '3 3' }}
          content={({ active, payload }) => {
            const point = payload?.[0]?.payload as DayPoint | undefined;
            if (!active || !point) return null;
            return (
              <TooltipCard
                title={point.label}
                rows={[{ label: point.count === 1 ? 'Trip' : 'Trips', value: point.count, color: brand }]}
              />
            );
          }}
        />
        <Area
          type="monotone"
          dataKey="count"
          stroke={brand}
          strokeWidth={2.5}
          fill={`url(#${gradientId})`}
          dot={(props: { cx?: number; cy?: number; index?: number; payload?: DayPoint }) =>
            props.payload && props.payload.count > 0 && props.cx !== undefined && props.cy !== undefined ? (
              <circle
                key={`dot-${props.index}`}
                cx={props.cx}
                cy={props.cy}
                r={3.5}
                fill={theme.color('surface')}
                stroke={brand}
                strokeWidth={2}
              />
            ) : (
              <g key={`dot-${props.index}`} />
            )
          }
          activeDot={{ r: 5, fill: brand, stroke: theme.color('surface'), strokeWidth: 2 }}
          isAnimationActive={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
