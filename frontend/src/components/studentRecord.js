// Veri setinde olmayan tek bir öğrenciyi eklemek ya da kaydı düzeltmek için.
// Belgedeki bilgiler bu kayıtla karşılaştırılır; boş bırakılan bilgi karşılaştırılmaz.
export const EMPTY_STUDENT = {
  student_number: '',
  first_name: '',
  last_name: '',
  national_id: '',
  nationality: 'T.C.',
  birth_date: '',
  department: '',
  class_year: '',
  submission_year: '',
  previous_internship_days: '',
  email: '',
  phone: '',
  health_status: '',
  home_address: '',
}

export const HEALTH_OPTIONS = [
  [1, 'Genel sağlık sigortası kapsamındayım'],
  [2, 'Anne-baba üzerinden sağlık yardımı alıyorum'],
  [3, 'SGK’ya tabi çalıştığımdan sağlık yardımım var'],
  [4, 'Bağ-Kur’a tabi çalıştığımdan sağlık yardımım var'],
  [5, 'Emekli Sandığı’na tabi çalıştığımdan sağlık yardımım var'],
  [6, 'Herhangi bir sosyal güvencem yok'],
]

// API'deki YYYY-AA-GG tarihini formdaki GG.AA.YYYY biçimine çevirir.
function toFormDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '')
  return match ? `${match[3]}.${match[2]}.${match[1]}` : value || ''
}

export function studentToForm(student) {
  const form = { ...EMPTY_STUDENT }
  for (const key of Object.keys(EMPTY_STUDENT)) {
    form[key] = student[key] == null ? '' : String(student[key])
  }
  form.birth_date = toFormDate(student.birth_date)
  return form
}
