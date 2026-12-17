<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { ApiFailure } from '@/api/errors'
import { useAuthStore } from '@/stores/auth'
import ErrorAlert from '@/components/ErrorAlert.vue'

// Login (REQ-ROLE-03): LDAP user or emergency admin; the session token goes into an httpOnly cookie.
const { t } = useI18n()
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const form = reactive({ login: '', password: '' })
const failure = ref<ApiFailure | null>(null)
const busy = ref(false)

function redirectTarget(): string {
  const redirect = route.query.redirect
  return typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('/login') ? redirect : '/'
}

async function submit(): Promise<void> {
  if (!form.login.trim() || !form.password) {
    failure.value = { status: 422, code: 'VALIDATION_ERROR', message: t('common.required'), details: [] }
    return
  }
  busy.value = true
  failure.value = null
  const result = await auth.login(form.login.trim(), form.password)
  busy.value = false
  if (result.ok) {
    await router.replace(redirectTarget())
    return
  }
  if (result.failure.status === 401) {
    failure.value = { ...result.failure, message: t('auth.login.error401') }
  } else if (result.failure.status === 503 || result.failure.status === 0) {
    failure.value = { ...result.failure, message: t('auth.login.errorUnavailable') }
  } else {
    failure.value = result.failure
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card">
      <h1>{{ t('auth.login.title') }}</h1>
      <p class="muted">{{ t('auth.login.subtitle') }}</p>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item :label="t('auth.login.login')" required>
          <el-input v-model="form.login" autocomplete="username" autofocus />
        </el-form-item>
        <el-form-item :label="t('auth.login.password')" required>
          <el-input v-model="form.password" type="password" show-password autocomplete="current-password" @keyup.enter="submit" />
        </el-form-item>
        <ErrorAlert :failure="failure" />
        <el-button type="primary" native-type="submit" :loading="busy" class="submit">{{ t('auth.login.submit') }}</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  padding-top: 10vh;
}
.login-card {
  width: 420px;
}
h1 {
  font-size: 20px;
  margin: 0 0 6px;
}
.submit {
  width: 100%;
}
</style>
