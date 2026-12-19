import { useEffect } from 'react'

// `active` doğru olduğu sürece `callback`'i belirli aralıkla çağırır (arka plan denetimini izlemek için).
export function usePolling(callback, active, intervalMs = 2500) {
  useEffect(() => {
    if (!active) return undefined
    const timer = setInterval(callback, intervalMs)
    return () => clearInterval(timer)
  }, [callback, active, intervalMs])
}
