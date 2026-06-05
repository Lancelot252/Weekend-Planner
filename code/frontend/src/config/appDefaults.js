export const DEFAULT_USER_ID = 'guest_local';
export const AUTH_SESSION_KEY = 'weekend-agent-auth';
export const CITY_SOURCE_KEY = 'weekend-agent-city-source';
export const DISTRICT_SOURCE_KEY = 'weekend-agent-district-source';
export const WEATHER_SOURCE_KEY = 'weekend-agent-weather-source';
export const EMAIL_ACCOUNT_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export const DISTRICT_ALL_VALUE = 'all';
export const AUTH_API_ENABLED = import.meta.env.VITE_ENABLE_AUTH_API !== '0';
export const RESERVED_MEMORY_API_ENABLED = import.meta.env.VITE_ENABLE_MEMORY_API !== '0';
export const DAY_MS = 24 * 60 * 60 * 1000;
export const PLANNING_DATE_WINDOW_DAYS = 14;
export const PLAN_TREE_POLL_INTERVAL_MS = 800;
export const PLAN_TREE_FIRST_POLL_DELAY_MS = 250;

export const PRESET_ACCOUNT_PASSWORDS = {
  family_demo: 'family123',
  friends_demo: 'friends123',
  solo_demo: 'solo123',
  explorer_demo: 'explore123',
  couple_demo: 'couple123'
};

export const ACCOUNT_DEFAULT_PROMPTS = {
  family_demo: '今天下午和家人孩子出去玩，孩子5岁，晚餐清淡一点',
  friends_demo: '这周末想和朋友聚一聚，晚餐热闹一点，路线不要太赶',
  solo_demo: '想一个人安静放松半天，找座位宽松、步行或短地铁可达的地方',
  explorer_demo: '想走一条有城市感和历史感的路线，愿意多走路，晚餐可以重口味一点',
  couple_demo: '想安排两个人的轻松约会，环境安静、有氛围，晚餐后可以散步'
};

export const DEFAULT_ACCOUNT_PROMPT = '今天想轻松安排半天，路线别太赶，吃饭和活动都尽量顺路。';

export const ACCOUNT_DEFAULT_PARTY_SIZE = {
  family_demo: 3,
  friends_demo: 4,
  solo_demo: 1,
  explorer_demo: 1,
  couple_demo: 2
};

export const SCENE_DEFAULT_PARTY_SIZE = {
  family: 3,
  friends: 4,
  solo: 1,
  couple: 2
};

export const screenNames = new Set([
  'home',
  'clarification',
  'onboarding',
  'candidates',
  'timeline',
  'detail',
  'confirm',
  'execution',
  'executionDetail',
  'memoryTrips',
  'memory'
]);

export const TRIP_FEEDBACK_TAGS = ['少排队', '动线顺', '餐厅满意', '太远', '太赶', '太吵'];

export const DEFAULT_QUICK_PROMPTS = [
  { key: 'picnic', icon: 'tree', label: '想去公园野餐', text: '今天下午想去公园野餐，晚餐清淡一点' },
  { key: 'indoor', icon: 'play', label: '找个室内亲子乐园', text: '今天下午想找个室内亲子乐园，孩子 5 岁，晚餐清淡一点' },
  { key: 'exhibition', icon: 'building', label: '看展逛街', text: '今天下午想看展逛街，安排轻松一点' },
  { key: 'coffee', icon: 'coffee', label: '找个咖啡馆', text: '今天下午找个安静咖啡馆，顺便安排晚餐' }
];

export const ACCOUNT_QUICK_PROMPTS = {
  family_demo: [
    ...DEFAULT_QUICK_PROMPTS,
    { key: 'family-science', icon: 'spark', label: '亲子科普馆', text: '想带孩子去一个室内科普馆或探索馆，少排队，晚餐清淡' },
    { key: 'family-nature', icon: 'walk', label: '自然步道', text: '想安排适合孩子的自然步道，路程短一点，中途有休息点' },
    { key: 'family-rain', icon: 'weather', label: '雨天亲子备选', text: '如果天气不好，优先安排室内亲子活动和近距离晚餐' }
  ],
  friends_demo: [
    { key: 'friends-bbq', icon: 'fork', label: '热闹聚餐', text: '这周末想和朋友聚餐，氛围热闹一点，交通不要太折腾' },
    { key: 'friends-bar', icon: 'coffee', label: '餐后小聚', text: '想安排朋友晚餐后继续聊天的小酒馆或咖啡馆，座位宽松' },
    { key: 'friends-photo', icon: 'building', label: '拍照街区', text: '想找适合拍照和逛街的街区，晚餐选择有特色一点' },
    { key: 'friends-game', icon: 'play', label: '桌游互动', text: '想安排朋友桌游或互动体验，再接一个附近晚餐' },
    { key: 'friends-short', icon: 'pin', label: '少跨区聚会', text: '想减少跨区移动，优先在同一个商圈安排吃饭和活动' }
  ],
  solo_demo: [
    { key: 'solo-cafe', icon: 'coffee', label: '安静咖啡馆', text: '想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆' },
    { key: 'solo-gallery', icon: 'building', label: '小众展览', text: '想看一个小众展览，避开人多排队，路线轻松一点' },
    { key: 'solo-walk', icon: 'walk', label: '短步行放松', text: '想安排短距离步行和轻食，整体节奏不要赶' },
    { key: 'solo-bookstore', icon: 'style', label: '书店独处', text: '想找书店或安静空间待一会儿，晚餐简单方便' }
  ],
  explorer_demo: [
    { key: 'explore-history', icon: 'building', label: '城市历史线', text: '想走一条有城市感和历史感的路线，可以多走路' },
    { key: 'explore-hidden', icon: 'spark', label: '小众探索', text: '想探索不太常规的街区和空间，允许一点惊喜和绕路' },
    { key: 'explore-walk', icon: 'walk', label: '长步行动线', text: '想安排一条可步行串联的路线，晚餐口味可以重一点' },
    { key: 'explore-night', icon: 'clock', label: '夜间城市感', text: '想傍晚到夜间感受城市氛围，加入夜景和特色餐厅' }
  ],
  couple_demo: [
    { key: 'couple-date', icon: 'heart', label: '轻松约会', text: '想安排两个人轻松约会，环境安静、有氛围，晚餐后可散步' },
    { key: 'couple-view', icon: 'spark', label: '夜景晚餐', text: '想找有夜景或氛围感的晚餐，再安排短距离散步' },
    { key: 'couple-gallery', icon: 'building', label: '看展约会', text: '想先看展或逛街，再找适合聊天的餐厅' },
    { key: 'couple-lowqueue', icon: 'clock', label: '少排队约会', text: '想避免排队和嘈杂，优先预约方便、座位舒服的地方' }
  ]
};

export const ONBOARDING_QUESTIONS = [
  {
    id: 'scene_preference',
    question: '你更常用这个账号安排哪类周末场景？',
    description: '这会决定账号默认更偏向独处、社交、亲子还是约会。',
    options: [
      { value: 'family', label: '家庭亲子', description: '适合带娃或家庭一起出门' },
      { value: 'friends', label: '朋友聚会', description: '更偏多人互动和热闹氛围' },
      { value: 'solo', label: '一个人放松', description: '更偏安静、低打扰和松弛感' },
      { value: 'couple', label: '两个人约会', description: '更偏氛围、仪式感和散步路线' }
    ]
  },
  {
    id: 'activity_preference',
    question: '如果只选一种活动气质，你更偏向哪种？',
    description: '会影响主链里优先出现的活动节点类型。',
    options: [
      { value: 'quiet_indoor', label: '安静室内', description: '书店、咖啡馆、展览、轻松室内空间' },
      { value: 'city_explore', label: '城市探索', description: 'citywalk、历史街区、路线感更强' },
      { value: 'photo_social', label: '拍照社交', description: '逛街、拍照、热闹有记忆点' },
      { value: 'romantic', label: '氛围仪式', description: '夜景、散步、适合聊天和约会' },
      { value: 'parent_child', label: '亲子互动', description: '互动体验、寓教于乐、适合小朋友' }
    ]
  },
  {
    id: 'novelty_preference',
    question: '你希望推荐更稳妥还是更有新鲜感？',
    description: '会影响推荐里“熟悉/探索”的权重。',
    options: [
      { value: 'stable', label: '熟悉稳妥', description: '优先低风险、少踩雷' },
      { value: 'balanced', label: '稳中带点新鲜', description: '大方向稳，允许一点变化' },
      { value: 'adventurous', label: '愿意探索新地方', description: '更接受小众和差异化节点' }
    ]
  },
  {
    id: 'mobility_preference',
    question: '你通常能接受多远的移动范围？',
    description: '会影响跨区、步行和换乘的容忍度。',
    options: [
      { value: 'near', label: '尽量近一点', description: '同商圈或短距离优先' },
      { value: 'district', label: '同区内都可以', description: '愿意在同一区里串联多个点' },
      { value: 'cross_district', label: '跨区也没问题', description: '为了体验可以接受更远的路线' }
    ]
  },
  {
    id: 'friction_preference',
    question: '你对排队、换乘和折腾的接受度更接近哪种？',
    description: '会影响是否主动避开热门排队和复杂动线。',
    options: [
      { value: 'low', label: '越少越好', description: '更偏低等待、低复杂度' },
      { value: 'medium', label: '适中即可', description: '稍微排队或换乘还能接受' },
      { value: 'high', label: '为了体验可以接受', description: '愿意为更好的点位付出一点成本' }
    ]
  },
  {
    id: 'food_preference',
    question: '默认餐食口味你更想往哪边靠？',
    description: '会成为账号冷启动时的基础餐饮偏好。',
    options: [
      { value: 'light', label: '清淡健康', description: '粤菜、轻食、低糖低脂更优先' },
      { value: 'social', label: '热闹聚餐', description: '火锅、烧烤、适合多人聚餐' },
      { value: 'cafe', label: '咖啡轻食', description: '咖啡馆、简餐、安静一点' },
      { value: 'bold', label: '重口特色', description: '更愿意尝试风味更明显的餐厅' }
    ]
  },
  {
    id: 'budget_preference',
    question: '这个账号更常用在哪个预算带？',
    description: '会影响排序时的人均消费预估。',
    options: [
      { value: 'low', label: '轻预算', description: '优先更省钱和可控' },
      { value: 'medium', label: '中等预算', description: '默认多数方案都能接受' },
      { value: 'high', label: '高预算', description: '更重体验和氛围，不先卡太死预算' }
    ]
  }
];

export function fallbackCitySources() {
  return [
    {
      source_id: 'guangzhou',
      region: 'guangzhou',
      city_name: '广州',
      city_code: '440100',
      default_district: 'tianhe',
      districts: [
        { district: DISTRICT_ALL_VALUE, district_name: '不限区', display_name: '广州全城', adcode: '440100', city_code: '440100', business_areas: [], default_location: '' },
        { district: 'tianhe', district_name: '天河区', display_name: '广州天河', adcode: '440106', city_code: '440100', business_areas: ['珠江新城', '体育西', '天河城'], default_location: '珠江新城' },
        { district: 'yuexiu', district_name: '越秀区', display_name: '广州越秀', adcode: '440104', city_code: '440100', business_areas: ['北京路', '小北', '淘金'], default_location: '北京路' },
        { district: 'panyu', district_name: '番禺区', display_name: '广州番禺', adcode: '440113', city_code: '440100', business_areas: ['万博', '长隆', '市桥'], default_location: '万博' },
        { district: 'haizhu', district_name: '海珠区', display_name: '广州海珠', adcode: '440105', city_code: '440100', business_areas: ['广州塔', '琶洲', '昌岗'], default_location: '广州塔' },
        { district: 'baiyun', district_name: '白云区', display_name: '广州白云', adcode: '440111', city_code: '440100', business_areas: ['白云山', '云城', '机场路'], default_location: '白云山' }
      ]
    }
  ];
}
