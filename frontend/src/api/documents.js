import { api } from './client'
import { blobErrorToJson, downloadFile } from './download'

// scan: taranmış belge okuyucusu seçimi ({ reader, consent }); reader boşsa sunucu varsayılanı kullanılır
function asFormData(file, plan, scan) {
  const form = new FormData()
  form.append('file', file)
  form.append('plan_start', plan.start)
  form.append('plan_end', plan.end)
  plan.weekdays.forEach((day) => form.append('plan_weekdays', day))
  if (scan?.reader) {
    form.append('scan_reader', scan.reader)
    form.append('external_consent', scan.consent ? 'true' : 'false')
  }
  return form
}

async function download(url, params, fallbackName) {
  try {
    await downloadFile(url, params, fallbackName)
  } catch (error) {
    throw await blobErrorToJson(error)
  }
}

export const documentsApi = {
  list: (params = {}) => api.get('/documents/', { params }).then((r) => r.data),
  get: (id) => api.get(`/documents/${id}/`).then((r) => r.data),
  scanReaders: () => api.get('/documents/scan-readers/').then((r) => r.data),
  upload: (file, plan, scan) => api.post('/documents/', asFormData(file, plan, scan)).then((r) => r.data),
  reupload: (id, file, plan, scan) =>
    api.post(`/documents/${id}/reupload/`, asFormData(file, plan, scan)).then((r) => r.data),
  setEngineerDepartment: (id, department) =>
    api.post(`/documents/${id}/engineer-department/`, { engineer_department: department }).then((r) => r.data),
  remove: (id) => api.delete(`/documents/${id}/`),
  complete: (id) => api.post(`/documents/${id}/complete/`).then((r) => r.data),
  reject: (id, note) => api.post(`/documents/${id}/reject/`, { note }).then((r) => r.data),
  updateNote: (id, adminNote) => api.patch(`/documents/${id}/`, { admin_note: adminNote }).then((r) => r.data),
  setGoogleForm: (id, formUrl) => api.put(`/documents/${id}/google-form/`, { form_url: formUrl }).then((r) => r.data),
  submitGoogleForm: (id) => api.post(`/documents/${id}/google-form/submit/`).then((r) => r.data),
  stats: (params = {}) => api.get('/documents/stats/', { params }).then((r) => r.data),
  googleForms: (params = {}) => api.get('/documents/google-forms/', { params }).then((r) => r.data),

  download: (id, filename) => download(`/documents/${id}/download/`, {}, filename),
  downloadReport: (params = {}) => download('/documents/report/', params, 'basvuru-raporu.xlsx'),
  // Döner: [[bölüm, öğrenci sayısı], ...]; her bölüm dosyada ayrı bir sayfadır.
  downloadEk17: (params = {}) =>
    download('/exports/ek17/', params, 'Ek-17.xlsx').then((headers) => {
      try {
        return JSON.parse(decodeURIComponent(headers?.['x-ek17-sheets'] ?? '[]'))
      } catch {
        return []
      }
    }),
}
