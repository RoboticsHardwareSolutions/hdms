import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, type GroupOut, type ProjectOut } from '@/api/client'

// Dictionaries (REQ-ART-02): projects `xx` and groups `zz` per (project, type). Cached in the store;
// `invalidate()` after admin changes.

export const useDictsStore = defineStore('dicts', () => {
  const projects = ref<ProjectOut[]>([])
  const groups = ref<GroupOut[]>([])
  const loadedProjects = ref(false)
  const loadedGroups = ref(false)

  async function loadProjects(): Promise<void> {
    const { data } = await api.GET('/api/v1/projects')
    projects.value = data ?? []
    loadedProjects.value = true
  }

  async function loadGroups(): Promise<void> {
    groups.value = []
    for (const project of projects.value) {
      const { data } = await api.GET('/api/v1/projects/{project_code}/groups', {
        params: { path: { project_code: project.project_code } },
      })
      if (data) groups.value.push(...data)
    }
    loadedGroups.value = true
  }

  async function ensureLoaded(): Promise<void> {
    if (!loadedProjects.value) await loadProjects()
    if (!loadedGroups.value) await loadGroups()
  }

  function groupsFor(project: string | null | undefined, type: string | null | undefined): GroupOut[] {
    return groups.value.filter(
      (group) => (!project || group.project_code === project) && (!type || group.item_type === type),
    )
  }

  function typesFor(project: string | null | undefined): string[] {
    const types = groups.value.filter((group) => !project || group.project_code === project).map((g) => g.item_type)
    return [...new Set(types)].sort()
  }

  const projectOptions = computed(() => projects.value.map((p) => ({ value: p.project_code, label: `${p.project_code} — ${p.title}` })))

  function invalidate(): void {
    loadedProjects.value = false
    loadedGroups.value = false
  }

  return {
    projects,
    groups,
    projectOptions,
    groupsFor,
    typesFor,
    ensureLoaded,
    loadProjects,
    loadGroups,
    invalidate,
  }
})
