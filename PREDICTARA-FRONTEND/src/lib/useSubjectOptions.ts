import { useApi } from './hooks'

type Course = { class_level: number; subjects: string[] }

export function useSubjectOptions(enabled = true) {
  const { data } = useApi<{ classes: Course[] }>(enabled ? '/curriculum/classes-and-subjects' : null)
  const courses = data?.classes ?? []
  return {
    subjects: [...new Set(courses.flatMap(c => c.subjects))].sort(),
    offered: (grade: number | undefined, subject: string) =>
      courses.some(c => c.class_level === grade && c.subjects.includes(subject)),
  }
}
