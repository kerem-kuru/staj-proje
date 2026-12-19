export const EMPTY_FILTERS = {
  q: '',
  status: '',
  department: '',
  read_method: '',
  form_status: '',
  uploaded_from: '',
  uploaded_to: '',
  start_from: '',
  start_to: '',
  ordering: 'yeni',
}

// Sadece dolu filtreleri API parametresine çevirir.
export function filterParams(filters) {
  return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== ''))
}
