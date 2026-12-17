<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'

type Status = 'unknown' | 'ok' | 'down'

// Home: backend liveness/readiness (plain fetch, no auth) and the current principal via the typed client.
const { t } = useI18n()
const auth = useAuthStore()
const liveness = ref<Status>('unknown')
const readiness = ref<Status>('unknown')

async function probe(url: string): Promise<Status> {
  try {
    const response = await fetch(url, { credentials: 'include' })
    return response.ok ? 'ok' : 'down'
  } catch {
    return 'down'
  }
}

onMounted(async () => {
  liveness.value = await probe('/healthz')
  readiness.value = await probe('/readyz')
  await auth.fetchMe()
})

function tagType(status: Status): 'success' | 'danger' | 'info' {
  if (status === 'ok') return 'success'
  if (status === 'down') return 'danger'
  return 'info'
}
</script>

<template>
  <div class="page">
    <h1>{{ t('home.title') }}</h1>
    <p class="muted">{{ t('home.subtitle') }}</p>

    <el-descriptions :title="t('home.backendStatus')" :column="1" border class="status">
      <el-descriptions-item :label="t('home.liveness')">
        <el-tag :type="tagType(liveness)">{{ t('home.' + liveness) }}</el-tag>
      </el-descriptions-item>
      <el-descriptions-item :label="t('home.readiness')">
        <el-tag :type="tagType(readiness)">{{ t('home.' + readiness) }}</el-tag>
      </el-descriptions-item>
      <el-descriptions-item :label="t('home.me')">
        <template v-if="auth.principal">
          <span class="login">{{ auth.principal.login }}</span>
          <el-tag v-for="role in auth.principal.roles" :key="role" size="small" class="role">{{ role }}</el-tag>
        </template>
        <span v-else class="muted">{{ t('home.anonymous') }}</span>
      </el-descriptions-item>
    </el-descriptions>
  </div>
</template>

<style scoped>
.status {
  max-width: 640px;
}
.login {
  margin-right: 8px;
}
.role {
  margin-right: 4px;
}
</style>
