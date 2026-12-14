import { ref, onUnmounted, watch, type Ref } from 'vue'
import type { ECharts } from 'echarts'
import type { Project } from '@/api/project'
import { useThemeMode } from '@/composables/useThemeMode'
import {
  filterProjectsByTimeRange,
  getGenreDistribution,
  getStatusDistribution,
  getWordCountByDate
} from '@/utils/homeStats'

export interface HomeChartsContext {
  projects: Ref<Project[]>
  statsTimeRange: Ref<string>
}

const PIE_COLORS = ['#f2a596', '#f6cf9a', '#a9cfae', '#c3bfe3', '#f0b8c8', '#8fbfc9', '#e2b98f']

/** 读取 <html> 上的主题变量；日间直接用原字面量，保证浅色外观不变 */
const cssVar = (name: string, fallback: string) => {
  if (typeof document === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return value || fallback
}
const isNight = () =>
  typeof document !== 'undefined' && document.documentElement.classList.contains('dark')
const pick = (light: string, nightVar: string) => (isNight() ? cssVar(nightVar, light) : light)

/** #rrggbb → rgba(r, g, b, a)；已经是 rgba 的原样返回 */
const withAlpha = (color: string, alpha: number) => {
  const m = color.match(/^#([0-9a-f]{6})$/i)
  if (!m) return color
  const n = parseInt(m[1], 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

const tooltipItem = () => ({
  trigger: 'item' as const,
  backgroundColor: pick('rgba(255, 253, 251, 0.96)', '--mk-shell'),
  borderColor: pick('#ece2d6', '--mk-border-2'),
  borderWidth: 1,
  textStyle: { color: pick('#3b332e', '--mk-ink') }
})

const axisStyle = () => ({
  axisLine: { lineStyle: { color: pick('#ece2d6', '--mk-border-2') } },
  axisLabel: { color: pick('#9c9187', '--mk-ink-3') }
})

const splitLine = () => ({ lineStyle: { color: pick('rgba(236, 226, 214, 0.6)', '--mk-line') } })

export function useHomeCharts(ctx: HomeChartsContext) {
  const genreChartRef = ref<HTMLDivElement | null>(null)
  const wordCountChartRef = ref<HTMLDivElement | null>(null)
  const statusChartRef = ref<HTMLDivElement | null>(null)

  let genreChart: ECharts | null = null
  let wordCountChart: ECharts | null = null
  let statusChart: ECharts | null = null

  let echartsModule: Promise<typeof import('echarts')> | null = null
  const loadEcharts = () => (echartsModule ||= import('echarts'))

  const renderGenreChart = (echarts: typeof import('echarts'), filtered: Project[]) => {
    if (!genreChartRef.value) return
    genreChart?.dispose()
    genreChart = echarts.init(genreChartRef.value)
    genreChart.setOption({
      backgroundColor: 'transparent',
      tooltip: { ...tooltipItem(), formatter: '{a} <br/>{b}: {c} ({d}%)' },
      legend: { orient: 'vertical', left: 10, textStyle: { color: pick('#6d635b', '--mk-ink-2') } },
      series: [
        {
          name: '项目类型',
          type: 'pie',
          radius: ['40%', '70%'],
          avoidLabelOverlap: false,
          itemStyle: {
            borderRadius: 8,
            borderColor: pick('#f6f0e8', '--mk-shell'),
            borderWidth: 2,
            color: (params: { dataIndex: number }) =>
              PIE_COLORS[params.dataIndex % PIE_COLORS.length]
          },
          label: { show: false, position: 'center' },
          emphasis: {
            label: {
              show: true,
              fontSize: 16,
              fontWeight: 'bold',
              color: pick('#3b332e', '--mk-ink')
            }
          },
          labelLine: { show: false },
          data: getGenreDistribution(filtered)
        }
      ]
    })
  }

  const renderWordCountChart = (echarts: typeof import('echarts'), filtered: Project[]) => {
    if (!wordCountChartRef.value) return
    wordCountChart?.dispose()
    wordCountChart = echarts.init(wordCountChartRef.value)
    const wordCountData = getWordCountByDate(filtered)

    if (wordCountData.values.length < 2) {
      wordCountChart.setOption({
        backgroundColor: 'transparent',
        xAxis: { show: false },
        yAxis: { show: false },
        series: [],
        graphic: [
          {
            type: 'text',
            left: 'center',
            top: 'middle',
            style: {
              text: '暂无足够数据生成趋势',
              fill: pick('#9c9187', '--mk-ink-3'),
              fontSize: 12,
              fontWeight: 500
            }
          }
        ]
      })
      return
    }

    const accent = pick('#c9553f', '--mk-accent')
    const gold = pick('#b8823a', '--mk-gold')

    wordCountChart.setOption({
      backgroundColor: 'transparent',
      tooltip: { ...tooltipItem(), trigger: 'axis' },
      grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
      xAxis: { type: 'category', boundaryGap: false, ...axisStyle() },
      yAxis: {
        type: 'value',
        scale: true,
        ...axisStyle(),
        axisLabel: { color: pick('#9c9187', '--mk-ink-3'), formatter: '{value} 字' },
        splitLine: splitLine()
      },
      series: [
        {
          name: '累计字数',
          type: 'line',
          stack: 'Total',
          data: wordCountData.values,
          smooth: true,
          lineStyle: {
            width: 3,
            color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
              { offset: 0, color: accent },
              { offset: 1, color: gold }
            ])
          },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: withAlpha(accent, 0.22) },
              { offset: 1, color: withAlpha(gold, 0.04) }
            ])
          },
          symbol: 'circle',
          symbolSize: 6,
          itemStyle: { color: accent },
          emphasis: {
            itemStyle: {
              color: '#fff',
              borderColor: accent,
              borderWidth: 2,
              shadowBlur: 10,
              shadowColor: withAlpha(accent, 0.35)
            }
          }
        }
      ]
    })
  }

  const renderStatusChart = (echarts: typeof import('echarts'), filtered: Project[]) => {
    if (!statusChartRef.value) return
    statusChart?.dispose()
    statusChart = echarts.init(statusChartRef.value)
    const statusData = getStatusDistribution(filtered)
    const accent = pick('#c9553f', '--mk-accent')
    const gold = pick('#b8823a', '--mk-gold')
    const sage = pick('#7fae8b', '--mk-sage')
    const sageSoft = pick('#b9d9c0', '--mk-sage-soft-2')
    statusChart.setOption({
      backgroundColor: 'transparent',
      tooltip: tooltipItem(),
      grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
      xAxis: { type: 'category', data: statusData.labels, ...axisStyle() },
      yAxis: { type: 'value', min: 0, minInterval: 1, ...axisStyle(), splitLine: splitLine() },
      series: [
        {
          data: statusData.values,
          type: 'bar',
          barWidth: '42%',
          label: {
            show: true,
            position: 'top',
            color: pick('#6d635b', '--mk-ink-2'),
            fontSize: 11,
            fontWeight: 600
          },
          itemStyle: {
            color: (params: { dataIndex: number }) =>
              [
                new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: sage },
                  { offset: 1, color: sageSoft }
                ]),
                new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: accent },
                  { offset: 1, color: gold }
                ])
              ][params.dataIndex],
            borderRadius: [4, 4, 0, 0]
          },
          emphasis: {
            itemStyle: { shadowBlur: 10, shadowColor: 'rgba(96, 74, 52, 0.16)' }
          }
        }
      ]
    })
  }

  const initCharts = async () => {
    if (!genreChartRef.value && !wordCountChartRef.value && !statusChartRef.value) return
    const echarts = await loadEcharts()
    const filtered = filterProjectsByTimeRange(ctx.projects.value, ctx.statsTimeRange.value)
    renderGenreChart(echarts, filtered)
    renderWordCountChart(echarts, filtered)
    renderStatusChart(echarts, filtered)
  }

  // 主题切换后重建图表：ECharts 画在 canvas 上，读不到 CSS 变量，只能重新取色
  const { version } = useThemeMode()
  watch(version, () => {
    void initCharts()
  })

  const handleChartResize = () => {
    genreChart?.resize()
    wordCountChart?.resize()
    statusChart?.resize()
  }

  window.addEventListener('resize', handleChartResize)
  onUnmounted(() => {
    window.removeEventListener('resize', handleChartResize)
    genreChart?.dispose()
    wordCountChart?.dispose()
    statusChart?.dispose()
  })

  return {
    genreChartRef,
    wordCountChartRef,
    statusChartRef,
    initCharts
  }
}
