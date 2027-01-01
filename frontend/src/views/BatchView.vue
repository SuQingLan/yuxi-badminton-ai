<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { api, fmtDuration, type Batch, type Stats } from '../lib/api'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const batch = ref<Batch | null>(null)
const stats = ref<Stats | null>(null)
const statsError = ref(false)
const loadError = ref('')
let pollTimer: number | undefined
let guardTimer: number | undefined

const id = computed(() => route.params.id as string)
const isActiveStatus = (s?: string) => ['queued', 'preparing', 'analysing', 'merging'].includes(s || '')
const isActive = computed(() => isActiveStatus(batch.value?.status))

function pct(v: number | undefined): string {
  return `${Math.round(Math.max(0, Math.min(1, v || 0)) * 100)}%`
}
function fmtTime(s: number): string {
  const m = Math.floor(s / 60)
  const sec = Math.floor(s % 60)
  return `${m}:${sec.toString().padStart(2, '0')}`
}
function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = undefined
  }
}
function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(refresh, 1500)
}
async function loadStats() {
  if (!batch.value || batch.value.status !== 'done') return
  statsError.value = false
  try {
    stats.value = await api.batchStats(batch.value.id)
  } catch {
    statsError.value = true
    stats.value = null
  }
}
async function refresh(): Promise<Batch | null> {
  try {
    const b = await api.batch(id.value)
    batch.value = b
    if (b.status === 'done') {
      stopPolling()
      if (!stats.value) await loadStats()
    } else if (!isActiveStatus(b.status)) {
      stopPolling()
    }
    return b
  } catch (e) {
    if (!batch.value) loadError.value = (e as Error).message
    return null
  }
}
async function load() {
  stopPolling()
  batch.value = null
  stats.value = null
  statsError.value = false
  loadError.value = ''
  const b = await refresh()
  if (b && isActiveStatus(b.status)) startPolling()
}
onMounted(() => {
  load()
  guardTimer = window.setInterval(() => {
    if (batch.value && isActiveStatus(batch.value.status) && !pollTimer) startPolling()
  }, 4000)
})
onUnmounted(() => {
  stopPolling()
  if (guardTimer) clearInterval(guardTimer)
})
watch(id, () => load())

async function cancel() {
  if (!batch.value) return
  if (!confirm(t('batch.confirmCancel'))) return
  try {
    batch.value = await api.cancelBatch(batch.value.id)
    startPolling()
  } catch (e) {
    alert((e as Error).message)
  }
}
async function removeBatch() {
  if (!batch.value) return
  if (!confirm(t('batch.confirmDelete'))) return
  try {
    await api.removeBatch(batch.value.id)
    router.push({ name: 'home' })
  } catch (e) {
    alert((e as Error).message)
  }
}
function backHome() {
  router.push({ name: 'home' })
}

const events = computed(() => stats.value?.events ?? null)
const rallies = computed(() => events.value?.rallies ?? [])
const players = computed(() => stats.value?.players ?? [])
const teams = computed(() => stats.value?.teams ?? [])
function teamName(side: number): string {
  return teams.value.find((x) => x.side === side)?.name || t(side === 0 ? 'setup.teamA' : 'setup.teamB')
}
function winnerName(side: number): string {
  return side === 0 || side === 1 ? teamName(side) : '—'
}
</script>

<template>
  <main class="container">
    <div class="head">
      <button class="btn ghost sm" @click="backHome">← {{ t('batch.back') }}</button>
      <div class="title-wrap">
        <div class="kicker">{{ t('batch.title') }}</div>
        <h1 class="title" :title="batch?.filename">{{ batch?.filename || '…' }}</h1>
      </div>
      <button
        v-if="batch && isActive"
        class="btn sm ghost danger"
        :disabled="batch.cancelling"
        @click="cancel"
      >
        {{ batch.cancelling ? t('batch.cancelling') : t('batch.cancel') }}
      </button>
      <button v-else-if="batch" class="btn sm ghost danger" @click="removeBatch">{{ t('batch.delete') }}</button>
    </div>

    <div v-if="loadError" class="error-box">{{ loadError }}</div>
    <template v-else-if="batch">
      <section class="panel status-panel">
        <div class="status-line">
          <span class="badge" :class="batch.status">{{ t(`batch.status.${batch.status}`) }}</span>
          <span class="muted small">
            {{ t('batch.options', { height: batch.options.height, fps: batch.options.fps, seconds: batch.options.segment_s }) }}
            · {{ t('batch.duration') }} {{ fmtDuration(batch.duration_s) }}
          </span>
        </div>
        <div class="overall"><div :style="{ width: pct(batch.progress) }" /></div>
        <div class="row between small muted">
          <span>{{ t('batch.current') }}：{{ pct(batch.progress) }}</span>
          <span>{{ t('batch.completed', { done: batch.completed_segments, total: batch.segments_total }) }}</span>
        </div>
        <p v-if="batch.status === 'done'" class="small ok">{{ t('batch.mergedReady') }}</p>
        <p v-else-if="batch.status === 'error'" class="error-box small">{{ t('batch.error') }}：{{ batch.error }}</p>
        <p v-else-if="batch.status === 'cancelled'" class="small muted">{{ t('batch.cancelledNote') }}</p>
        <p v-else class="small muted">{{ t(`batch.hint.${batch.status}`) }}</p>
      </section>

      <section v-if="batch.status === 'done' && batch.merged" class="panel merged-panel">
        <h2>{{ t('batch.mergedTitle') }}</h2>
        <video
          class="merged-video"
          :src="api.batchVideoUrl(batch.id, batch.updated_at)"
          controls
          playsinline
          preload="metadata"
        />
        <div class="downloads">
          <a class="btn primary" :href="api.batchDownloadUrl(batch.id)" download>{{ t('batch.downloadVideo') }}</a>
          <a class="btn" :href="api.batchStatsUrl(batch.id)" download="merged_stats.json">{{ t('batch.downloadStats') }}</a>
          <a class="btn" :href="api.batchMatchUrl(batch.id)" download>{{ t('batch.downloadMatch') }}</a>
        </div>

        <template v-if="stats && events">
          <div class="stat-grid">
            <div class="stat">
              <div class="stat-label">{{ t('batch.score') }}</div>
              <div class="stat-value">{{ events.score_end?.[0] ?? 0 }} – {{ events.score_end?.[1] ?? 0 }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">{{ t('batch.rallies') }}</div>
              <div class="stat-value">{{ events.rally_count }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">{{ t('batch.shots') }}</div>
              <div class="stat-value">{{ events.shots_total }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">{{ t('batch.avgShots') }}</div>
              <div class="stat-value">{{ events.avg_shots_per_rally != null ? events.avg_shots_per_rally.toFixed(1) : '—' }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">{{ t('batch.longestRally') }}</div>
              <div class="stat-value">{{ events.longest_rally_shots }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">{{ t('batch.resolution') }}</div>
              <div class="stat-value small-val">
                {{ batch.merged.height ?? batch.options.height }}p · {{ Math.round(batch.merged.fps ?? batch.options.fps) }}fps
              </div>
            </div>
          </div>

          <h3>{{ t('batch.players') }}</h3>
          <div class="table-wrap">
            <table class="tbl">
              <thead>
                <tr>
                  <th>{{ t('batch.player') }}</th>
                  <th>{{ t('batch.team') }}</th>
                  <th>{{ t('batch.distance') }}</th>
                  <th>{{ t('batch.avgSpeed') }}</th>
                  <th>{{ t('batch.maxSpeed') }}</th>
                  <th>{{ t('batch.sprints') }}</th>
                  <th>{{ t('batch.detection') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="p in players" :key="p.pid">
                  <td>{{ p.name }}</td>
                  <td>{{ p.team || teamName(p.side) }}</td>
                  <td>{{ Math.round(p.distance_m) }} m</td>
                  <td>{{ p.avg_speed_kmh.toFixed(1) }} km/h</td>
                  <td>{{ p.max_speed_kmh.toFixed(1) }} km/h</td>
                  <td>{{ p.sprints }}</td>
                  <td>{{ p.detection_rate_pct.toFixed(0) }}%</td>
                </tr>
              </tbody>
            </table>
          </div>

          <h3>{{ t('batch.ralliesTitle') }}</h3>
          <p v-if="!rallies.length" class="muted small">{{ t('batch.ralliesEmpty') }}</p>
          <div v-else class="table-wrap">
            <table class="tbl">
              <thead>
                <tr>
                  <th>#</th>
                  <th>{{ t('batch.time') }}</th>
                  <th>{{ t('batch.shotsCol') }}</th>
                  <th>{{ t('batch.winner') }}</th>
                  <th>{{ t('batch.scoreAfter') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in rallies" :key="r.index">
                  <td>{{ r.index + 1 }}</td>
                  <td>{{ fmtTime(r.start_t) }} ({{ r.duration_s.toFixed(0) }}s)</td>
                  <td>{{ r.shots }}</td>
                  <td>{{ winnerName(r.winner_side) }}</td>
                  <td>{{ r.score_after?.[0] }} – {{ r.score_after?.[1] }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <p v-else-if="statsError" class="small error-text">{{ t('batch.statsError') }}</p>
        <p v-else class="small muted">{{ t('batch.loadingStats') }}</p>

        <p class="small muted note">{{ t('batch.note') }}</p>
      </section>

      <section class="panel segments-panel">
        <div class="row between">
          <h2>{{ t('batch.segmentsTitle') }}</h2>
          <span class="small muted">{{ t('batch.completed', { done: batch.completed_segments, total: batch.segments_total }) }}</span>
        </div>
        <p v-if="batch.status === 'done'" class="small muted">{{ t('batch.mergedDone') }}</p>
        <p v-else class="small muted">{{ t('batch.waitingMerged') }}</p>
        <div class="seg-list">
          <div v-for="seg in batch.segments" :key="seg.index" class="seg-row" :class="seg.status">
            <div class="seg-head">
              <span class="seg-name">{{ t('batch.segmentN', { n: seg.index + 1, total: batch.segments_total }) }}</span>
              <span class="muted small">{{ fmtTime(seg.start) }} – {{ fmtTime(seg.end) }}</span>
              <span class="badge" :class="seg.status">{{ t(`batch.segStatus.${seg.status}`) }}</span>
            </div>
            <div class="seg-bar">
              <div :style="{ width: pct(seg.status === 'pending' ? 0 : seg.progress) }" />
            </div>
            <div class="small muted seg-meta">
              <span v-if="seg.summary">
                {{ t('batch.segSummary', { rallies: seg.summary.rallies ?? 0, shots: seg.summary.shots ?? 0 }) }}
              </span>
              <span v-if="seg.error" class="error-text">{{ seg.error }}</span>
            </div>
          </div>
        </div>
      </section>
    </template>
    <p v-else class="muted">{{ t('batch.loading') }}</p>
  </main>
</template>

<style scoped>
.head {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 14px;
  min-width: 0;
}
.title-wrap {
  flex: 1;
  min-width: 0;
}
.title {
  font-size: 22px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.status-panel,
.merged-panel,
.segments-panel {
  margin-bottom: 16px;
}
.status-line {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.overall {
  height: 10px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.08);
  overflow: hidden;
  margin-bottom: 6px;
}
.overall > div {
  height: 100%;
  background: linear-gradient(90deg, var(--accent, #4fd8ff), #7cf7c4);
  transition: width 0.4s;
}
.merged-video {
  width: 100%;
  max-height: 70vh;
  border-radius: 10px;
  background: #000;
  display: block;
  margin-bottom: 10px;
}
.downloads {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
  margin: 12px 0 16px;
}
.stat {
  border: 1px solid var(--line, rgba(255, 255, 255, 0.1));
  border-radius: 10px;
  padding: 10px 12px;
  background: rgba(255, 255, 255, 0.03);
}
.stat-label {
  font-size: 12px;
  color: var(--muted, #9fb0c0);
}
.stat-value {
  font-size: 24px;
  font-weight: 700;
  margin-top: 2px;
}
.stat-value.small-val {
  font-size: 17px;
  padding-top: 6px;
}
h3 {
  margin: 16px 0 8px;
}
.table-wrap {
  overflow-x: auto;
}
.tbl {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.tbl th,
.tbl td {
  padding: 7px 8px;
  border-bottom: 1px solid var(--line, rgba(255, 255, 255, 0.1));
  text-align: left;
  white-space: nowrap;
}
.tbl th {
  color: var(--muted, #9fb0c0);
  font-weight: 600;
}
.note {
  margin-top: 14px;
  line-height: 1.6;
}
.seg-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
}
.seg-row {
  border: 1px solid var(--line, rgba(255, 255, 255, 0.1));
  border-radius: 8px;
  padding: 8px 10px;
}
.seg-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.seg-name {
  font-weight: 600;
  font-size: 13px;
  flex: 1;
  min-width: 110px;
}
.seg-bar {
  height: 4px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.08);
  overflow: hidden;
  margin-top: 6px;
}
.seg-bar > div {
  height: 100%;
  background: var(--accent, #4fd8ff);
  transition: width 0.3s;
}
.seg-meta {
  margin-top: 4px;
  min-height: 1em;
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.seg-row.pending {
  opacity: 0.65;
}
@media (max-width: 640px) {
  .head {
    flex-wrap: wrap;
  }
  .title {
    font-size: 18px;
  }
}
</style>
