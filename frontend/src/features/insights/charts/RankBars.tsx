import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import { formatInt, type ColorToken, type RankRow } from '../insightsModel';
import { useChartTheme } from '../useChartTheme';
import { TooltipCard } from './ChartTooltip';

/** Horizontal bars for a ranking (top destinations). Values are printed at the bar's end. */
export default function RankBars({
  rows,
  noun,
  token = 'brand',
}: {
  rows: RankRow[];
  noun: string;
  token?: ColorToken;
}) {
  const theme = useChartTheme();
  const height = Math.max(150, rows.length * 62 + 24);
  const fill = theme.color(token);

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart
        data={rows}
        layout="vertical"
        margin={{ top: 4, right: 40, left: 0, bottom: 0 }}
        barCategoryGap={14}
        accessibilityLayer={false}
      >
        <CartesianGrid horizontal={false} stroke={theme.color('line', 0.14)} strokeDasharray="3 6" />
        <XAxis type="number" hide domain={[0, 'dataMax']} />
        <YAxis
          type="category"
          dataKey="name"
          width={112}
          tickLine={false}
          axisLine={false}
          tick={{ fill: theme.color('fg-2'), fontSize: 12 }}
        />
        <Tooltip
          cursor={{ fill: theme.color('line', 0.08) }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as RankRow | undefined;
            if (!active || !row) return null;
            return <TooltipCard title={row.name} rows={[{ label: noun, value: formatInt(row.value), color: fill }]} />;
          }}
        />
        <Bar dataKey="value" fill={fill} radius={[0, 8, 8, 0]} maxBarSize={26} isAnimationActive={false}>
          <LabelList
            dataKey="value"
            position="right"
            formatter={(value: unknown) => formatInt(Number(value))}
            style={{ fill: theme.color('fg'), fontSize: 12, fontVariantNumeric: 'tabular-nums' }}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
