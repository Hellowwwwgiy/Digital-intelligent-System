-- 实验 2 业务库建表脚本（SeekDB / MySQL 协议）
-- 用法：在 SeekDB SQL 连接中依次执行；运行 lab2/demo.py 时会自动重建同名库。

create database if not exists lab2;
use lab2;

drop table if exists qa_logs;
drop table if exists chunks;
drop table if exists materials;
drop table if exists enrollments;
drop table if exists courses;
drop table if exists users;

create table users (
    id            int primary key,
    username      varchar(32) not null,
    password_hash varchar(64) not null,
    display_name  varchar(32) not null,
    role          varchar(8)  not null,
    unique key uk_users_username (username)
);

create table courses (
    id          int primary key,
    code        varchar(16)  not null,
    title       varchar(128) not null,
    teacher_id  int          not null,
    capacity    int          not null,
    description varchar(255),
    unique key uk_courses_code (code),
    constraint fk_courses_teacher foreign key (teacher_id) references users (id)
);

-- 选课记录：联合主键天然阻止同一学生重复选同一门课
create table enrollments (
    course_id  int not null,
    student_id int not null,
    status     varchar(8) not null default 'active',
    primary key (course_id, student_id),
    key idx_enrollments_student (student_id),
    constraint fk_enrollments_course foreign key (course_id) references courses (id),
    constraint fk_enrollments_student foreign key (student_id) references users (id)
);

create table materials (
    id         int primary key,
    course_id  int not null,
    owner_id   int not null,
    visibility varchar(8)  not null,
    title      varchar(128) not null,
    file_name  varchar(160) not null,
    file_path  varchar(300) not null,
    file_type  varchar(16) not null,
    size_kb    int not null,
    content    string,
    created_at timestamp default current_timestamp,
    key idx_materials_course_vis (course_id, visibility),
    key idx_materials_owner (owner_id),
    constraint fk_materials_course foreign key (course_id) references courses (id),
    constraint fk_materials_owner foreign key (owner_id) references users (id)
);

-- 分块表：与向量 collection 一一对应，便于统计与审计
create table chunks (
    id          varchar(64) primary key,
    material_id int not null,
    course_id   int not null,
    owner_id    int not null,
    visibility  varchar(8) not null,
    chunk_index int not null,
    content     string,
    key idx_chunks_material (material_id),
    key idx_chunks_course_vis (course_id, visibility),
    constraint fk_chunks_material foreign key (material_id) references materials (id)
);

create table qa_logs (
    id         int primary key,
    course_id  int,
    student_id int,
    question   string,
    answer     string,
    citations  json,
    backend    varchar(32),
    created_at timestamp default current_timestamp,
    key idx_qa_logs_student (student_id)
);
