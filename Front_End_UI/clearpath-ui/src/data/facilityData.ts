// Facility Cheat Sheet Data
// Contains detailed information about each facility for sales reps
// Source: /Users/benjamincastro/Documents/FACILITY INF/

export interface FacilityInfo {
  name: string
  location: {
    address: string
    city: string
    state: string
    zip: string
  }
  beds: number
  phone: string
  admissionsPhone?: string
  website: string
  services: string[]
  insurance: string[]
  lengthOfStay: string
  phonePolicy: string
  keyHighlights: string[]
  accreditations?: string[]
  rates?: {
    detox?: string
    residential?: string
    php?: string
    iop?: string
  }
  team?: {
    role: string
    name: string
    phone?: string
  }[]
  amenities?: string[]
  therapies?: string[]
}

export const FACILITY_DATA: Record<string, FacilityInfo> = {
  'Bright Mission Recovery': {
    name: 'Bright Mission Recovery',
    location: {
      address: '35400 Via Famero Drive',
      city: 'Acton',
      state: 'CA',
      zip: '93510'
    },
    beds: 6,
    phone: '(747) 444-3284',
    website: 'brightmissionrecovery.com',
    services: ['Detox (DTX)', 'Residential (RTC)', 'PHP', 'IOP (affiliated)', 'Sober Living (affiliated)'],
    insurance: ['TRICARE', 'TriWest'],
    lengthOfStay: 'DTX: 30-40 days | RES: 30-40 days | PHP: 3-6 months',
    phonePolicy: 'DTX: Full blackout (no phone). RTC: Phone access 3-6pm with phone contract. Working professionals may get additional access outside group hours if approved.',
    keyHighlights: [
      'TRICARE specialist',
      'Military-friendly environment',
      'Joint Commission accredited',
      'Therapy dog on property',
      '6-acre property with luxury amenities'
    ],
    accreditations: ['Joint Commission', 'DHCS', 'LegitScript'],
    rates: {
      detox: '$1,100/day',
      residential: '$1,000/day',
      php: '$900/day',
      iop: '$13,000/month'
    },
    team: [
      { role: 'Medical Director', name: 'Dr. Martin Sahakyan, MD', phone: '(747) 444-3284' },
      { role: 'Clinical Director', name: 'Jamila Charles-Cometa, LMFT-CS' },
      { role: 'Program Director', name: 'Carol Silva, CADC III-CS' },
      { role: 'Case Manager', name: 'Aren Vaijan, SUDRC' },
      { role: 'Psychiatrist', name: 'Dr. Jahavaharian, MD' },
      { role: 'Therapist', name: 'Chris Hopsgood, AMFT' }
    ],
    amenities: [
      '6-acre property with ~5,500 sq ft home',
      '3 large bedrooms with walk-in closets & double vanity',
      '2 kitchens with 24-hour stocked snacks',
      '8 TVs throughout house',
      'Game room with PS5',
      'Basketball court',
      'Outdoor firepit & waterfall',
      'Therapy dog "Bear"',
      'Gym pass / gym access',
      'Private chef (Mon-Fri)',
      'Housekeeping 4x/week',
      'Fluff-and-fold laundry service',
      'Regular outings (beach, movies, go-karts)'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      '12-Step oriented care (AA, NA, CA)',
      'Holistic modalities',
      'Yoga (every Monday)',
      'Grounding (every Monday)',
      'SMART Recovery tools'
    ]
  },

  'Golden Road Recovery': {
    name: 'Golden Road Recovery',
    location: {
      address: '22560 Lassen St.',
      city: 'Chatsworth',
      state: 'CA',
      zip: '91311'
    },
    beds: 12,
    phone: '(747) 202-0920',
    website: 'goldenroadrecovery.com',
    services: ['Detox (DTX)', 'Residential (RTC)'],
    insurance: ['N/A - Confirm case-by-case'],
    lengthOfStay: 'Flexible - confirm with admissions',
    phonePolicy: 'No phones during treatment. Professional exceptions available case-by-case at clinical/program level.',
    keyHighlights: [
      'Joint Commission accredited',
      'LegitScript certified',
      'Equine therapy available',
      'Hiking trails adjacent to property',
      'AA-based + SMART Recovery pathways'
    ],
    accreditations: ['Joint Commission', 'LegitScript', 'DHCS'],
    rates: {
      detox: '$1,300/day (flexible)',
      residential: '$1,100/day (flexible)'
    },
    team: [
      { role: 'Medical Director', name: 'Lucille Thomas, MD', phone: '(747) 202-0920' },
      { role: 'Clinical Director / Program Director', name: 'Jason Aaronson' }
    ],
    amenities: [
      'Several private rooms available',
      'Semi-shared bathrooms',
      'TVs (can be provided during detox)',
      'Pool',
      'Gym with boxing bag',
      'Basketball court',
      'Hiking trails adjacent to property',
      'Pool table and ping pong',
      'In-house chef',
      'Restaurant outings',
      'Beach and movie outings'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Family therapy',
      'Group therapy',
      'Individual therapy',
      'Medical detox',
      'Yoga',
      'Equine therapy',
      'Hiking',
      'Nutritionist consultations'
    ]
  },

  'LA Wellness Haven': {
    name: 'LA Wellness Haven',
    location: {
      address: '8908 Canby Ave',
      city: 'Northridge',
      state: 'CA',
      zip: '91325'
    },
    beds: 6,
    phone: '(818) 475-4555',
    website: 'lawellnesshaven.com',
    services: ['Detox (DTX)', 'Residential (RTC)'],
    insurance: ['N/A - Confirm case-by-case'],
    lengthOfStay: '30-35 days (30/60/90-day options available)',
    phonePolicy: 'DTX: Blackout period (no phone). RTC: 4 hours phone access per day. Professional exceptions case-by-case.',
    keyHighlights: [
      'Joint Commission accredited',
      'LegitScript certified',
      'Theme park outings (Six Flags, Universal)',
      'Family-oriented, home-like environment',
      'AA-based philosophy'
    ],
    accreditations: ['Joint Commission', 'LegitScript', 'DHCS'],
    rates: {
      detox: '$9,300/day',
      residential: '$9,000/day'
    },
    team: [
      { role: 'Medical Director', name: 'Eric Chaghouri, MD', phone: '(818) 475-4555' },
      { role: 'Clinical Director', name: 'Amy Karman' },
      { role: 'Program Director', name: 'David Harlow' },
      { role: 'Case Manager', name: 'Sharis Escobar' },
      { role: 'Psychiatrist', name: 'Thaias Siewert' },
      { role: 'Therapist', name: 'Michele Lambert' }
    ],
    amenities: [
      'TVs in every room',
      'Private bathrooms in all rooms',
      'Fresh linens provided',
      'Pool',
      'Game room',
      'Basketball court',
      'Art therapy spaces',
      'PlayStation',
      'Arcade games',
      'Haircuts, nails, massages (RES level)',
      'Catering + in-house chef'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Motivational Interviewing (MI)',
      'Medical detox',
      'Medication-Assisted Treatment (MAT)',
      'Group therapy',
      'Individual therapy',
      'Relapse prevention',
      'Kickboxing',
      'Meditation',
      'Yoga'
    ]
  },

  'New Beginnings Detox Recovery': {
    name: 'New Beginnings Detox Recovery',
    location: {
      address: '13992 Aztec St',
      city: 'Sylmar',
      state: 'CA',
      zip: '91342'
    },
    beds: 6,
    phone: '(818) 336-6295',
    admissionsPhone: '(818) 220-4388',
    website: 'nbrehab.com',
    services: ['Detox (DTX)', 'Residential (RTC)'],
    insurance: ['N/A - Not currently contracted'],
    lengthOfStay: 'DTX: 5-14 days | RES: 30-45 days',
    phonePolicy: '5-day blackout on admission. During blackout: one supervised "safe call" on speaker. After blackout: one 15-min personal call/day on facility phone. Sponsor calls allowed daily (don\'t count toward limit).',
    keyHighlights: [
      'Multiple recovery pathways (AA, Faith-based, SMART, Refuge, Celebrate Recovery)',
      'Professional chef Mon-Sat',
      'Private rooms available',
      'Graduation Wall with alumni quotes',
      'Joint Commission accredited'
    ],
    accreditations: ['Joint Commission', 'DHCS'],
    rates: {
      detox: '$1,500/day',
      residential: '$1,500/day'
    },
    team: [
      { role: 'Medical Director / Psychiatrist', name: 'Neda Javaherian, MD', phone: '(818) 220-4388' },
      { role: 'Clinical Director', name: 'Mehrnaz Ravanbakhsh, LMFT' },
      { role: 'Program Director', name: 'Maria Sanchez, SUDCC' },
      { role: 'Case Manager', name: 'Jordan Owrey, SUDCC' }
    ],
    amenities: [
      'Private rooms available',
      'All bedrooms have private bathrooms and TVs',
      'Warm, home-like environment',
      'Holiday décor year-round',
      'Graduation Wall',
      'Outdoor workout equipment',
      'Gaming console',
      'Garden space',
      'Chef on-site Mon-Sat',
      'Family-style dining'
    ],
    therapies: [
      'Individual therapy (one-on-one)',
      'Group therapy',
      'Cognitive Behavioral Therapy (CBT)',
      'Motivational Interviewing (MI)',
      'Psychoeducation',
      'Family therapy (optional)',
      'MAT support',
      'Mindfulness',
      'Meditation and grounding'
    ]
  },

  'Peak Path Health': {
    name: 'Peak Path Health',
    location: {
      address: '2462 Solar Drive',
      city: 'Los Angeles',
      state: 'CA',
      zip: '90046'
    },
    beds: 18,
    phone: '(213) 772-2702',
    website: 'peakpathhealth.com',
    services: ['Detox (DTX)', 'Residential (RTC)'],
    insurance: ['Out-of-network (OON) only'],
    lengthOfStay: 'DTX: 5-7 days | RTC: 18-25 days',
    phonePolicy: '3-day blackout on admission. After blackout: phone allowed between group/clinical hours. Executive home has electronic flexibility with dedicated office/meeting space.',
    keyHighlights: [
      'Luxury Hollywood Hills mansions',
      'Executive/professional track available',
      '$1,600-$4,500/day (varies by home/room)',
      'Stand-up Comedy Therapy',
      'Weekly live music nights',
      'Multiple recovery pathways (AA/NA/CA, Refuge, SMART)'
    ],
    accreditations: ['DHCS'],
    rates: {
      detox: '$1,600-$4,500/day',
      residential: '$1,600-$4,500/day'
    },
    team: [
      { role: 'Medical Director', name: 'Dr. Eric Chigouri, MD (Addiction Psychiatrist)', phone: '(213) 772-2702' },
      { role: 'Clinical Director', name: 'Steve Dixon, LMFT' },
      { role: 'Program Director', name: 'Bridget Carney, CDAC' },
      { role: 'Case Manager', name: 'Jade Mackie, CDAC' }
    ],
    amenities: [
      'Luxury mansions in Hollywood Hills',
      'Private suites with ensuite bathrooms',
      'Panoramic views of Hollywood Hills',
      'Swimming pool',
      'Hot tub',
      'Sauna and steam rooms',
      'Tennis court',
      'Private gym with personal trainers',
      'Basketball courts',
      'Hiking trails (protected parkland)',
      'Massage and spa services',
      'Private chef daily'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Internal Family Systems (IFS)',
      'Individual therapy',
      'Family therapy',
      'Group therapy',
      'Psychodrama',
      'Experiential therapy',
      'Stand-up Comedy Therapy',
      'Medical detox',
      'Yoga',
      'Breathwork',
      'Contrast therapy (sauna & cold plunge)',
      'Acupuncture',
      'Massage therapy',
      'Music therapy'
    ]
  },

  'Quest Behavioral Health': {
    name: 'Quest Behavioral Health',
    location: {
      address: '43828 47th St. West',
      city: 'Lancaster',
      state: 'CA',
      zip: '93536'
    },
    beds: 6,
    phone: '(661) 579-6666',
    website: 'questbehavioralhealth.com',
    services: ['Residential (RTC) - Mental Health Focus'],
    insurance: ['Anthem', 'TRICARE', 'VA / TriWest'],
    lengthOfStay: '30-60 days',
    phonePolicy: '72-hour blackout on admission. After blackout: phone use requires Case Manager approval. Professional exceptions case-by-case.',
    keyHighlights: [
      'PRIMARY FOCUS: Mental health residential',
      'Can accommodate SUD history when clinically appropriate',
      'TRICARE / VA in-network',
      'Joint Commission accredited',
      'EMDR available'
    ],
    accreditations: ['Joint Commission', 'DHCS', 'CA Dept of Social Services'],
    rates: {
      residential: '$1,300/day'
    },
    team: [
      { role: 'Medical Director / Psychiatrist', name: 'Dr. Neda Javaherian, MD', phone: '(661) 579-6666' },
      { role: 'Clinical Director', name: 'Stephanie Alvarez, LMFT' },
      { role: 'Program Director', name: 'Marine Guloyan, ACSW' },
      { role: 'Case Manager', name: 'Kimberly M.' }
    ],
    amenities: [
      'TVs in resident rooms',
      'Outdoor recreation area',
      'On-site gym (when cleared)',
      'Clean, home-like environment',
      'On-site chef (3 meals/day)',
      'Future expansion with pool planned'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Trauma-Informed Care',
      'EMDR',
      'Family and couples therapy',
      'Yoga',
      'Mindfulness practices',
      'Physical training therapy',
      'Music therapy'
    ]
  },

  'West Hollywood ATC': {
    name: 'West Hollywood ATC',
    location: {
      address: '9024 Harratt St',
      city: 'West Hollywood',
      state: 'CA',
      zip: '90069'
    },
    beds: 12,
    phone: '(855) 702-0218',
    website: 'westhollywoodatc.com',
    services: ['Detox (DTX)', 'Residential (RTC)'],
    insurance: ['N/A - Not currently contracted'],
    lengthOfStay: 'DTX: ~7 days | RES: ~20 days',
    phonePolicy: 'Phone use with staff on case-by-case basis. Clinicians determine appropriate usage.',
    keyHighlights: [
      'Near Sunset Strip - high-end area',
      'All-new construction and renovation',
      'Harvard-trained Medical Director (47 years experience)',
      'CARF 3.7 and 3.5 accredited',
      'Private gated location with pool'
    ],
    accreditations: ['Joint Commission', 'CARF 3.7', 'CARF 3.5'],
    rates: {
      detox: '$1,500/day',
      residential: '$1,500/day'
    },
    team: [
      { role: 'Medical Director', name: 'Dr. Jason Hymes, MD, MPH, FACPM, FASAM, QME', phone: '(855) 702-0218' },
      { role: 'Clinical Director', name: 'Roxy Radnia, LMFT' },
      { role: 'Facility Director', name: 'Jennifer Blackmon' }
    ],
    amenities: [
      '40" flat-screen TVs in every room',
      '65" TVs in dens',
      'All-new construction',
      'Two houses on one property',
      'Private gated location',
      'Private pool',
      'Full kitchen',
      'Two rooms with en-suite bathrooms',
      'Private chef on site',
      'Gourmet breakfast/lunch/dinner',
      '24-hour snacks'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Mindfulness program',
      'Breathing practices',
      'Life-skills training',
      'Coping-skills development',
      'Relapse prevention',
      'HIIT (high-intensity interval training)',
      'Muay Thai',
      'Boxing',
      'Nutrition groups'
    ]
  },

  'Willow Ridge Recovery Center': {
    name: 'Willow Ridge Recovery Center',
    location: {
      address: '24 South Holmdel Road, Suite 2-B',
      city: 'Holmdel',
      state: 'NJ',
      zip: '07733'
    },
    beds: 0,
    phone: '(855) 508-6972',
    website: 'willowridgerecovery.com',
    services: ['PHP', 'IOP', 'Outpatient (OP)'],
    insurance: ['Out-of-network'],
    lengthOfStay: 'PHP: 30-45 days | IOP: 3-6 months',
    phonePolicy: 'Cell phones allowed. Clinical staff sets appropriate boundaries to protect group/therapy time.',
    keyHighlights: [
      'PHP/IOP/OP ONLY - No residential beds',
      'NEW JERSEY location',
      'Sober living coordination (not owned by facility)',
      'Comprehensive vocational support',
      'Joint Commission accredited'
    ],
    accreditations: ['Joint Commission', 'LegitScript'],
    rates: {
      php: '$850/day',
      iop: '$500/day'
    },
    team: [
      { role: 'Clinical Team', name: 'Femi Omidire', phone: '(855) 508-6972' },
      { role: 'Clinical Team', name: 'Vahid Osman' },
      { role: 'Clinical Team', name: 'Caitlin Moore' }
    ],
    amenities: [
      'Sober living coordination (external)',
      'Catered meals',
      'Case management',
      'Housing assistance',
      'Insurance/benefits assistance',
      'Legal/court coordination',
      'Transportation planning',
      'Discharge planning'
    ],
    therapies: [
      'Cognitive Behavioral Therapy (CBT)',
      'Dialectical Behavior Therapy (DBT)',
      'Motivational Interviewing (MI)',
      'Trauma-informed therapy',
      'Relapse prevention',
      'Solution-focused therapy',
      'Individual psychotherapy',
      'Group therapy',
      'Family therapy',
      'Couples therapy',
      '12-Step facilitation',
      'SMART Recovery',
      'MAT coordination',
      'Psychiatric evaluation'
    ]
  }
}

// Export facility names for dropdown
export const FACILITY_NAMES = Object.keys(FACILITY_DATA)

// Helper function to find facility by partial name match
export const findFacility = (searchName: string): FacilityInfo | null => {
  const searchLower = searchName.toLowerCase()

  // Try exact match first
  if (FACILITY_DATA[searchName]) {
    return FACILITY_DATA[searchName]
  }

  // Try case-insensitive match
  const exactMatch = FACILITY_NAMES.find(name => name.toLowerCase() === searchLower)
  if (exactMatch) {
    return FACILITY_DATA[exactMatch]
  }

  // Try partial match
  const partialMatch = FACILITY_NAMES.find(name =>
    name.toLowerCase().includes(searchLower) ||
    searchLower.includes(name.toLowerCase().split(' ')[0])
  )
  if (partialMatch) {
    return FACILITY_DATA[partialMatch]
  }

  return null
}
