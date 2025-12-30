# ClearPath UI - Marketing Analytics Platform

A modern, responsive front-end application for ClearPath Marketing Analytics built with React, TypeScript, and Tailwind CSS.

## Features

### 🔐 Authentication
- Clean login page with form validation
- Mock authentication (no backend required)

### 🏠 Module Picker
- Three main workspace modules:
  - **Database Explorer** - Browse tables and data
  - **Customer Dashboard** - View KPIs and campaign metrics
  - **Marketing Analyst** - Chat interface for data insights

### 📊 Database Module
- Read-only table explorer with schemas
- Search and filter functionality
- Row detail drawer
- Export to CSV

### 📈 Customer Dashboard
- 5 Key KPI cards with trend indicators
- Interactive campaign performance table
- Time-series charts using Recharts
- Campaign detail panel with metrics
- Customer and date range selectors

### 💬 Marketing Analyst
- Chat-based interface
- Quick suggestion chips
- Formatted responses with tables and bullet points
- Context panel showing active filters
- Copy CSV functionality

## Tech Stack

- **React 18** - UI framework
- **TypeScript** - Type safety
- **Vite** - Build tool and dev server
- **Tailwind CSS v4** - Styling
- **React Router** - Navigation
- **Recharts** - Data visualization
- **Lucide React** - Icons

## Getting Started

### Installation
```bash
npm install
```

### Development
```bash
npm run dev
```

The app will be available at http://localhost:5173/

### Build
```bash
npm run build
```

## Design System

### Colors
- **Primary**: #0A84FF - Main brand color for CTAs
- **Gray Ink**: #1E1E1E - Headings and primary text
- **Accent Success**: #10B981 - Positive indicators
- **Accent Warning**: #F59E0B - Alerts
- **Background**: #F7FAFC - Page background

## Mock Data

All data is frontend-only mock data located in src/data/mockData.ts

## Browser Support

- Chrome (latest)
- Firefox (latest)
- Safari (latest)
- Edge (latest)
