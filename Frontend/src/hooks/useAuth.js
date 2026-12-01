import { useContext } from 'react'
import { AuthContext } from '../context/authContextInstance'

/** Acceso al estado y acciones de la sesión del usuario. */
export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth debe utilizarse dentro de un AuthProvider')
  }
  return context
}

export default useAuth
