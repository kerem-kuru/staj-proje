import { useEffect, useRef } from 'react'

// Pop-up uyarı penceresi. Esc ya da "Tamam" ile kapanır; açılınca odak düğmeye gider.
export function Modal({ title, children, onClose, tone = 'error' }) {
  const buttonRef = useRef(null)

  useEffect(() => {
    buttonRef.current?.focus()
    const onKey = (event) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className={`modal modal-${tone}`}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="modal-title">{title}</h2>
        <div>{children}</div>
        <div className="actions">
          <button type="button" ref={buttonRef} onClick={onClose}>
            Tamam
          </button>
        </div>
      </div>
    </div>
  )
}
