export type Product = {
  id: number;
  name_bn: string;
  name_en: string;
  price_bdt: number;
  base_price_bdt?: number;
  discount_percent?: number;
  free_delivery?: boolean;
  stock: number;
  category: string;
  description_bn: string | null;
  description_en: string | null;
  image_url: string | null;
  compare_at_bdt: number | null;
  rating_demo: number | null;
};
export type Item = {
  product_id: number;
  name_bn: string;
  name_en: string;
  qty: number;
  unit_price_bdt: number;
};
export type Order = {
  id: string;
  status: string;
  payment_method: string;
  payment_status?: string;
  total_bdt: number;
  items?: Item[];
  address?: string;
  courier_status: string;
  created_at: string;
  updated_at?: string;
  updated_by?: string;
};
export type Profile = {
  name: string;
  phone: string;
  city: string;
  email: string;
};
export const statuses: Record<string, string> = {
  pending_cod: "নিশ্চিত করার অপেক্ষায়",
  confirmed: "কনফার্মড",
  packed: "প্যাক করা হয়েছে",
  shipped: "পথে আছে",
  delivered: "ডেলিভারি হয়েছে",
  cancelled: "বাতিল",
};
