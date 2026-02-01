# ⚡ FiUnamFS

**FiUnamFS** es un sistema de archivos virtual desarrollado en **Python**, inspirado en el manejo de discos tipo FAT, que opera sobre un archivo de imagen (`.img`).  
Incluye **interfaz gráfica moderna**, **operaciones multihilo** y **gestión de archivos a bajo nivel**.

Proyecto académico desarrollado para la **Facultad de Ingeniería – UNAM**.

---

## 🧠 ¿Qué es FiUnamFS?

FiUnamFS es un **sistema de archivos personalizado** que simula el funcionamiento de un disco real:

- Usa un **archivo binario** como medio de almacenamiento
- Maneja **superbloque**, **directorio**, **clusters** y **datos**
- Implementa asignación **contigua**
- Permite **listar, copiar, importar y eliminar archivos**
- Es **thread-safe** usando `threading.Lock`
- Cuenta con una **interfaz gráfica (Tkinter)**

---

## 🗂️ Estructura del sistema de archivos

### 📌 Superbloque
Ubicado en el **cluster 0**, contiene:

- Nombre del sistema: `FiUnamFS`
- Versión: `26-1`
- Tamaño de cluster
- Número de clusters del directorio
- Total de clusters
- Etiqueta de volumen

---

### 📁 Directorio
- Ocupa múltiples clusters después del superbloque
- Cada entrada mide **64 bytes**
- Contiene:
  - Tipo de archivo
  - Nombre (14 caracteres ASCII)
  - Cluster inicial
  - Tamaño en bytes
  - Fecha de creación
  - Fecha de modificación

---

### 💾 Área de datos
- Almacenamiento contiguo
- Cada archivo ocupa uno o más clusters consecutivos
- Los clusters se asignan automáticamente

---

## ⚙️ Funcionalidades principales

### 📋 Listar archivos
- Lee el directorio
- Muestra metadatos
- Ejecutado en un hilo separado

### 📥 Exportar archivo
- Copia un archivo desde FiUnamFS al sistema local
- Evita sobreescrituras automáticamente

### 📤 Importar archivo
- Copia archivos del sistema local a FiUnamFS
- Verifica espacio contiguo disponible
- Actualiza el directorio

### 🗑️ Eliminar archivo
- Marca la entrada como eliminada
- Libera clusters lógicamente

---

## 🖥️ Interfaz Gráfica

Desarrollada con **Tkinter**, incluye:

- Diseño moderno (dark mode)
- Tabla de archivos con iconos
- Ventanas modales
- Notificaciones tipo *toast*
- Estadísticas de uso

---

## 🧵 Concurrencia

El sistema usa:

```python
threading.Lock()
